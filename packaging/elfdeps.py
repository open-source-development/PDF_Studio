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

"""Work out which shared libraries an ELF bundle really needs.

The dynamic loader does not simply look for a library in the directories of
the operating system. It walks a search path that every file carries in its
own ``DT_RUNPATH``, and the special ``$ORIGIN`` in that path stands for the
directory the file was opened from.

That has two consequences that are easy to get wrong:

* ``$ORIGIN`` is the directory the loader opened the file *from*, not the
  directory the file really lives in. A bundle that offers the same library
  under two names -- a real file and a symbolic link -- therefore behaves
  differently depending on which name the loader happened to use.
* A run path entry that does not start with ``$ORIGIN`` and is not absolute
  is interpreted relative to the current working directory, so the
  application would only start from one particular directory.

This module reproduces the loader's search for a directory of files, so the
build can prove that a bundle is self-contained without having to install it
first.

The check is deliberately strict: a library is only counted as found when it
is inside the bundle. The C runtime and the dynamic loader are the
exception, because they cannot be bundled.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


# The C runtime and the dynamic loader. These belong to the operating system
# and can never be bundled.
GLIBC_CORE = {
    "ld-linux-x86-64.so.2",
    "ld-linux-aarch64.so.1",
    "libc.so.6",
    "libm.so.6",
    "libdl.so.2",
    "libpthread.so.0",
    "libresolv.so.2",
    "librt.so.1",
    "libutil.so.1",
    "libnsl.so.1",
    "libanl.so.1",
    "libcrypt.so.1",
    "libmvec.so.1",
}


def is_elf(path: Path) -> bool:
    """Return whether the file starts with the ELF magic number."""

    try:
        with open(path, "rb") as handle:
            return handle.read(4) == b"\x7fELF"
    except OSError:
        return False


def _objdump(path: Path) -> str:
    """Return the output of ``objdump -p`` for an ELF file.

    The tool is part of binutils and it is not installed everywhere. A
    missing tool must not be mistaken for a file without dependencies: that
    would make the self-containment check report an incomplete bundle as a
    complete one. The failure is therefore raised instead of being hidden.
    """

    try:
        result = subprocess.run(
            ["objdump", "-p", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as error:
        raise RuntimeError(
            "objdump is required to read the dependencies of an ELF file; "
            "install it with 'apt-get install binutils'"
        ) from error
    if result.returncode != 0:
        raise RuntimeError(
            f"objdump could not read {path}: {result.stderr.strip()}"
        )
    return result.stdout


def read_needed(path: Path) -> list[str]:
    """Return the ``DT_NEEDED`` entries of an ELF file."""

    if not is_elf(path):
        # A file that is not an ELF file has no dynamic section at all.
        return []
    out = _objdump(path)
    needed = []
    for line in out.splitlines():
        if "NEEDED" in line:
            parts = line.split()
            if len(parts) >= 2:
                needed.append(parts[-1])
    return needed


def read_runpath(path: Path) -> list[str]:
    """Return the ``DT_RUNPATH`` entries of an ELF file.

    The value is read with ``objdump`` rather than with ``patchelf``, so
    that the check does not need the patcher to be installed.
    """

    if not is_elf(path):
        return []
    out = _objdump(path)
    for line in out.splitlines():
        match = re.match(r"\s*(?:RPATH|RUNPATH)\s+(.*)$", line)
        if match:
            value = match.group(1).strip()
            return [entry for entry in value.split(":") if entry]
    return []


def elf_files(root: Path) -> list[Path]:
    """Every ELF file in a directory, symbolic links excluded."""

    found = []
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        if is_elf(path):
            found.append(path)
    return sorted(found)


def directory_index(root: Path) -> dict[Path, set[str]]:
    """Map every directory in the bundle to the file names it holds."""

    index: dict[Path, set[str]] = {}
    for current, directories, files in os.walk(root):
        directory = Path(current)
        index.setdefault(directory, set()).update(files)
    return index


def search_directories(path: Path, runpath: list[str]) -> list[Path]:
    """The directories the loader would search for a dependency of *path*.

    ``DT_RUNPATH`` is not inherited, so only the file's own run path is
    used. ``$ORIGIN`` stands for the directory the file was opened from.
    """

    origin = path.parent
    directories: list[Path] = []
    for entry in runpath:
        if entry == "$ORIGIN":
            candidate = origin
        elif entry.startswith("$ORIGIN/"):
            candidate = origin / entry[len("$ORIGIN/"):]
        elif os.path.isabs(entry):
            candidate = Path(entry)
        else:
            # A plain relative path is relative to the current working
            # directory, which makes the result depend on where the
            # application is started from. It is not usable.
            continue
        # The loader resolves the ".." components before it looks at the
        # directory, so the path has to be normalised as well.
        candidate = Path(os.path.normpath(candidate))
        if candidate not in directories:
            directories.append(candidate)
    return directories


def missing_dependencies(
    root: Path,
    allowed: set[str] | None = None,
    runpaths: dict[Path, list[str]] | None = None,
) -> list[tuple[Path, str]]:
    """Return the libraries the bundle needs but does not contain.

    Only libraries inside the bundle count as found. A library that is only
    available on the build host would make the installer useless on another
    machine, so it is reported as missing.
    """

    allowed = GLIBC_CORE if allowed is None else allowed
    index = directory_index(root)
    missing: list[tuple[Path, str]] = []
    for path in elf_files(root):
        if runpaths is not None and path in runpaths:
            runpath = runpaths[path]
        else:
            runpath = read_runpath(path)
        directories = search_directories(path, runpath)
        for soname in read_needed(path):
            if soname in allowed:
                continue
            found = False
            for directory in directories:
                try:
                    directory.relative_to(root)
                except ValueError:
                    # Outside the bundle: not a bundled copy.
                    continue
                if soname in index.get(directory, ()):
                    found = True
                    break
            if not found:
                missing.append((path, soname))
    return missing


def relative_runpath_entries(runpath: list[str]) -> list[str]:
    """The run path entries that depend on the current working directory."""

    return [
        entry
        for entry in runpath
        if entry and not entry.startswith("$") and not os.path.isabs(entry)
    ]
