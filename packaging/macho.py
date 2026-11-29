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
"""

from __future__ import annotations

import struct
from pathlib import Path

__all__ = [
    "ARCH_ARM64",
    "ARCH_X86_64",
    "MachoInfo",
    "describe_arches",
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


def _arch_name(cputype: int) -> str:
    return _ARCH_NAMES.get(cputype & 0xFFFFFFFF, f"cpu-{cputype:#x}")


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
