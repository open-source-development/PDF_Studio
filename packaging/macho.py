# PDF Studio - a local-first desktop PDF workspace.
#
# Copyright (C) 2026 Sandeep Lohani
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Minimal Mach-O inspection helpers.

The universal2 build needs to know which CPU architectures a Mach-O file
contains, and the installer verifier needs to report the same information for
a built ``.app``.  Both only read file headers, so the helpers work on any
host operating system and need no third-party dependency.

Two container formats are understood:

* a *thin* file, which holds one architecture, and
* a *fat* file, which holds a table of architecture slices.

Only the header is parsed.  The slice table is enough to list the supported
architectures, which is all the packaging scripts require.

The module also reads the deployment target that a Mach-O file declares.  A
binary that was compiled for a newer macOS release than the one a user runs
refuses to start, and the version is recorded in the load commands rather than
in the header, so a small parser for ``LC_BUILD_VERSION`` and
``LC_VERSION_MIN_MACOSX_VERSION`` is included.
"""

from __future__ import annotations

import struct
from pathlib import Path

__all__ = [
    "ARCH_ARM64",
    "ARCH_X86_64",
    "MachoInfo",
    "describe_arches",
    "deployment_target",
    "is_macho",
    "macho_arches",
    "read_macho",
]

# Thin Mach-O magics.
_MH_MAGIC = 0xFEEDFACE
_MH_MAGIC_64 = 0xFEEDFACF

# Fat container magics.
_FAT_MAGIC = 0xCAFEBABE
_FAT_MAGIC_64 = 0xCAFEBABF

_CPU_ARCH_ABI64 = 0x01000000
_CPU_TYPE_X86 = 7
_CPU_TYPE_ARM = 12

CPU_TYPE_X86_64 = _CPU_TYPE_X86 | _CPU_ARCH_ABI64
CPU_TYPE_ARM64 = _CPU_TYPE_ARM | _CPU_ARCH_ABI64

ARCH_X86_64 = "x86_64"
ARCH_ARM64 = "arm64"

_ARCH_NAMES = {
    CPU_TYPE_X86_64: ARCH_X86_64,
    CPU_TYPE_ARM64: ARCH_ARM64,
    _CPU_TYPE_X86: "i386",
    _CPU_TYPE_ARM: "arm",
}

# Load commands that carry the deployment target of a binary.
_LC_VERSION_MIN_MACOSX_VERSION = 0x24
_LC_BUILD_VERSION = 0x32

# The platform identifiers used by LC_BUILD_VERSION.
_PLATFORM_NAMES = {
    1: "macOS",
    2: "iOS",
    3: "tvOS",
    4: "watchOS",
    6: "macCatalyst",
}

# macOS releases, indexed by their major version.  Only the releases that a
# user can still run today are listed; anything newer is reported as-is.
_MACOS_RELEASES = {
    10: {
        15: "10.15 Catalina",
        14: "10.14 Mojave",
        13: "10.13 High Sierra",
    },
    11: {0: "11.0 Big Sur"},
    12: {0: "12.0 Monterey"},
    13: {0: "13.0 Ventura"},
    14: {0: "14.0 Sonoma"},
    15: {0: "15.0 Sequoia"},
    26: {0: "26.0"},
}


def _arch_name(cputype: int) -> str:
    return _ARCH_NAMES.get(cputype & 0xFFFFFFFF, f"cpu-{cputype:#x}")


class MachoInfo:
    """The architecture slices found in one Mach-O file."""

    __slots__ = ("fat", "arches")

    def __init__(self, fat: bool, arches: set[str]) -> None:
        self.fat = fat
        self.arches = arches

    @property
    def is_universal(self) -> bool:
        """True when the file carries more than one architecture."""

        return len(self.arches) > 1

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        kind = "fat" if self.fat else "thin"
        return f"MachoInfo({kind}, {sorted(self.arches)})"


def read_macho(path: Path) -> MachoInfo | None:
    """Return the architecture information for *path*, or ``None``.

    ``None`` means the file is not a Mach-O image, which is the normal case
    for Python sources, data files and archives.
    """

    try:
        with open(path, "rb") as handle:
            header = handle.read(8)
            if len(header) < 4:
                return None

            big_magic = struct.unpack_from(">I", header, 0)[0]
            if big_magic in (_FAT_MAGIC, _FAT_MAGIC_64):
                return _read_fat(handle, big_magic, header)

            little_magic = struct.unpack_from("<I", header, 0)[0]
            if little_magic in (_MH_MAGIC, _MH_MAGIC_64):
                if len(header) < 8:
                    return None
                cputype = struct.unpack_from("<i", header, 4)[0]
                return MachoInfo(False, {_arch_name(cputype)})
    except (OSError, struct.error, ValueError):
        return None
    return None


def _read_fat(handle, magic: int, header: bytes) -> MachoInfo | None:
    """Parse the slice table of a fat container."""

    try:
        count = struct.unpack_from(">I", header, 4)[0]
    except struct.error:
        return None

    entry_size = 32 if magic == _FAT_MAGIC_64 else 20
    table = handle.read(entry_size * count)
    if len(table) < entry_size * count:
        return None

    arches: set[str] = set()
    for index in range(count):
        offset = index * entry_size
        cputype = struct.unpack_from(">i", table, offset)[0]
        arches.add(_arch_name(cputype))
    return MachoInfo(True, arches)


def is_macho(path: Path) -> bool:
    """True when *path* is a Mach-O executable or library."""

    return read_macho(path) is not None


def macho_arches(path: Path) -> set[str]:
    """Return the set of architectures in *path* (empty when not Mach-O)."""

    info = read_macho(path)
    return set(info.arches) if info is not None else set()


def describe_arches(path: Path) -> str:
    """Return a short human-readable architecture summary for *path*."""

    info = read_macho(path)
    if info is None:
        return "not Mach-O"
    arches = ", ".join(sorted(info.arches)) or "unknown"
    return f"{arches} ({'fat' if info.fat else 'thin'})"


def _decode_version(value: int) -> str:
    """Turn a packed ``x.y.z`` version into text."""

    major = (value >> 16) & 0xFFFF
    minor = (value >> 8) & 0xFF
    patch = value & 0xFF
    return f"{major}.{minor}.{patch}"


def _macos_release(major: int, minor: int) -> str:
    """Name the macOS release a version number belongs to."""

    releases = _MACOS_RELEASES.get(major)
    if not releases:
        return ""
    return releases.get(minor, "")


def _read_slice_versions(data: bytes) -> list[tuple[int, int, int, str]]:
    """Read the deployment targets of every slice of a Mach-O file.

    Returns a list of ``(major, minor, patch, platform)`` tuples.  An empty
    list means the file declares no deployment target at all, which is the
    case for files that were built before the load command existed.
    """

    if len(data) < 8:
        return []

    little_magic = struct.unpack_from("<I", data, 0)[0]
    if little_magic not in (_MH_MAGIC, _MH_MAGIC_64):
        big_magic = struct.unpack_from(">I", data, 0)[0]
        if big_magic in (_FAT_MAGIC, _FAT_MAGIC_64):
            return _read_fat_versions(data)
        return []

    is_64 = little_magic == _MH_MAGIC_64
    try:
        ncmds, _sizeofcmds = struct.unpack_from("<II", data, 16)
    except struct.error:
        return []

    offset = 32 if is_64 else 28
    versions: list[tuple[int, int, int, str]] = []
    for _ in range(ncmds):
        if offset + 8 > len(data):
            break
        cmd, cmdsize = struct.unpack_from("<II", data, offset)
        if cmdsize < 8:
            break
        if cmd == _LC_BUILD_VERSION:
            # struct build_version_command { cmd; cmdsize; platform; minos;
            #                                  sdk; ntools; }
            try:
                platform, minos, _sdk, _ntools = struct.unpack_from(
                    "<IIII", data, offset + 8
                )
            except struct.error:
                offset += cmdsize
                continue
            major = (minos >> 16) & 0xFFFF
            minor = (minos >> 8) & 0xFF
            patch = minos & 0xFF
            name = _PLATFORM_NAMES.get(platform, str(platform))
            versions.append((major, minor, patch, name))
        elif cmd == _LC_VERSION_MIN_MACOSX_VERSION:
            try:
                version, _sdk = struct.unpack_from("<II", data, offset + 8)
            except struct.error:
                offset += cmdsize
                continue
            major = (version >> 16) & 0xFFFF
            minor = (version >> 8) & 0xFF
            patch = version & 0xFF
            versions.append((major, minor, patch, "macOS"))
        offset += cmdsize
    return versions


def _read_fat_versions(data: bytes) -> list[tuple[int, int, int, str]]:
    """Read the deployment targets of every slice of a fat binary."""

    try:
        count = struct.unpack_from(">I", data, 4)[0]
    except struct.error:
        return []

    entry_size = 32 if struct.unpack_from(">I", data, 0)[0] == _FAT_MAGIC_64 else 20
    versions: list[tuple[int, int, int, str]] = []
    for index in range(count):
        offset = 8 + index * entry_size
        if offset + entry_size > len(data):
            break
        slice_offset = struct.unpack_from(">I", data, offset + 8)[0]
        if slice_offset + 32 > len(data):
            continue
        versions.extend(_read_slice_versions(data[slice_offset:]))
    return versions


def deployment_target(path: Path) -> tuple[int, int, int] | None:
    """Return the highest deployment target declared by *path*.

    ``None`` means the file declares no target, or is not a Mach-O file.  The
    highest target is returned because a fat binary has one per slice and the
    slice with the highest target is the one that limits where the file can
    run.
    """

    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None

    versions = _read_slice_versions(data)
    macos = [entry for entry in versions if entry[3] in ("macOS", "1")]
    if not macos:
        return None
    return max((entry[0], entry[1], entry[2]) for entry in macos)


def describe_deployment_target(path: Path) -> str:
    """Return a human-readable description of the deployment target."""

    target = deployment_target(path)
    if target is None:
        return "no deployment target"
    major, minor, patch = target
    release = _macos_release(major, minor)
    text = _decode_version((major << 16) | (minor << 8) | patch)
    if release:
        return f"{text} ({release})"
    return text


# The CPU type codes from <mach/machine.h>. They identify which slice of a
# fat binary a deployment target belongs to.
_CPU_TYPE_X86_64 = 0x01000007
_CPU_TYPE_ARM64 = 0x0100000C


def _cpu_type_name(cpu_type: int) -> str:
    """Return the short name of a CPU type."""

    if cpu_type == _CPU_TYPE_X86_64:
        return "x86_64"
    if cpu_type == _CPU_TYPE_ARM64:
        return "arm64"
    return f"cpu{cpu_type}"


def slice_deployment_targets(path: Path) -> dict[str, tuple[int, int, int]]:
    """Return the deployment target of every architecture slice of a file.

    A universal binary carries one slice per architecture, and the slices do
    not have to agree: PySide6 6.4.3 ships an x86_64 slice that runs on
    macOS 10.14 and an arm64 slice that needs macOS 11.0, because no Apple
    Silicon Mac ever ran an older system.

    The result maps the architecture name to the highest deployment target
    among that architecture's slices. Thin binaries report the single
    architecture they contain.
    """

    try:
        data = path.read_bytes()
    except OSError:
        return {}

    if len(data) < 8:
        return {}

    little_magic = struct.unpack_from("<I", data, 0)[0]
    if little_magic in (_MH_MAGIC, _MH_MAGIC_64):
        cpu_type = struct.unpack_from("<i", data, 4)[0]
        versions = _read_slice_versions(data)
        macos = [entry for entry in versions if entry[3] in ("macOS", "1")]
        if not macos:
            return {}
        name = _cpu_type_name(cpu_type & 0xFFFFFFFF)
        return {name: max((e[0], e[1], e[2]) for e in macos)}

    big_magic = struct.unpack_from(">I", data, 0)[0]
    if big_magic not in (_FAT_MAGIC, _FAT_MAGIC_64):
        return {}

    try:
        count = struct.unpack_from(">I", data, 4)[0]
    except struct.error:
        return {}

    entry_size = 32 if big_magic == _FAT_MAGIC_64 else 20
    result: dict[str, tuple[int, int, int]] = {}
    for index in range(count):
        offset = 8 + index * entry_size
        if offset + entry_size > len(data):
            break
        if entry_size == 32:
            cpu_type = struct.unpack_from(">i", data, offset)[0]
        else:
            cpu_type = struct.unpack_from(">i", data, offset)[0]
        slice_offset = struct.unpack_from(
            ">I" if entry_size == 20 else ">Q", data, offset + (8 if entry_size == 20 else 16)
        )[0]
        if slice_offset + 4 > len(data):
            continue
        versions = _read_slice_versions(data[slice_offset:])
        macos = [entry for entry in versions if entry[3] in ("macOS", "1")]
        if not macos:
            continue
        name = _cpu_type_name(cpu_type & 0xFFFFFFFF)
        target = max((e[0], e[1], e[2]) for e in macos)
        previous = result.get(name)
        if previous is None or target > previous:
            result[name] = target
    return result


def deployment_target_for_arch(path: Path, arch: str) -> tuple[int, int, int] | None:
    """Return the deployment target of one architecture slice of a file.

    ``arch`` is ``x86_64`` or ``arm64``. A file that has no slice for that
    architecture returns ``None``: the bundle cannot run on it at all, which
    is a different problem from a deployment target that is too new.
    """

    targets = slice_deployment_targets(path)
    if not targets:
        # A file that carries no load command at all is treated as compatible
        # with every architecture, so that the caller does not have to know
        # which files are Mach-O binaries.
        return None
    return targets.get(arch)
