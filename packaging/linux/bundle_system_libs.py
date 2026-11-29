#!/usr/bin/env python3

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

"""Bundle the system libraries a frozen PDF Studio build still needs.

PyInstaller collects the Python runtime, Qt, ONNX Runtime and the native
wheels, but it leaves the operating system's own graphics libraries alone:
``libxcb``, ``libwayland``, ``libdrm`` and the OpenGL dispatchers are
resolved from the build host at run time. A machine that does not have those
packages installed therefore fails to start the application, even though the
bundle contains everything else.

This script closes that gap. It walks the ELF files in the bundle, collects
every library they need, copies the ones that are not already inside the
bundle into a private directory, and rewrites the run-time search path of
every bundled file so that the private copies are found first.

It also removes the symbolic links PyInstaller leaves behind. PyInstaller
keeps the real file of a library in the directory the wheel put it in and
leaves a link to it in ``_internal``, so that the same library can be found
under two names. The loader may open it through either of them, and
``$ORIGIN`` in a run path is the directory the loader opened the file from,
not the directory the file really lives in. A library that is opened through
the link therefore gets a run path that points at the wrong directories and
does not find its own dependencies. Removing the links leaves every library
with exactly one path in the bundle, which makes ``$ORIGIN`` unambiguous.

Two private directories are used, and the order between them matters:

``syslibs``
    Everything that belongs to the application: the XCB client libraries,
    Wayland, the TIFF codec and so on. These are always taken from the
    bundle, so that the application behaves the same on every machine.

``gllibs``
    The OpenGL and EGL dispatchers. These are tied to the machine's graphics
    driver, so the operating system's own copy is preferred when it exists
    and the bundled copy is only a fallback for a machine that has no
    graphics stack at all. A proprietary driver and a generic dispatch library
    from a different release do not mix, and this ordering makes sure that
    they never do.

Only the C runtime is left to the operating system. Bundling glibc itself is
not possible: the dynamic loader, ``libc`` and the other core objects have to
match the kernel and the rest of the system, and a second copy of them in an
application directory breaks the process in ways that are very hard to debug.

Usage::

    python packaging/linux/bundle_system_libs.py dist/pdfstudio
    python packaging/linux/bundle_system_libs.py dist/pdfstudio --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from elfdeps import (  # noqa: E402  (the path has to be set up first)
    GLIBC_CORE,
    missing_dependencies,
    read_needed,
    relative_runpath_entries,
)


# The OpenGL and EGL dispatchers. They are bundled as a fallback, but the
# operating system's own copy is used first so that the dispatcher always
# matches the graphics driver on the machine.
GRAPHICS_DISPATCH = {
    "libGL.so.1",
    "libGLX.so.0",
    "libGLdispatch.so.0",
    "libEGL.so.1",
    "libEGLdispatch.so.0",
    "libOpenGL.so.0",
}

# The graphics driver itself is specific to the graphics card and is opened
# by path rather than by soname, so it can never be bundled.
GRAPHICS_VENDOR = {
    "libgbm.so.1",
    "libGLX_mesa.so.0",
    "libEGL_mesa.so.0",
    "libnvidia-glcore.so",
}

# Libraries that are no longer in the current Ubuntu release but are still
# needed by a plugin in the bundle. Qt's TIFF image plugin links against the
# older libtiff ABI, so that exact file is fetched from the archive.
#
# Each soname maps to a list of URLs, newest first. The archive drops a
# package as soon as a security update replaces it, so a single pinned URL
# breaks the build with a 404 the moment upstream publishes a new revision.
# The candidates are tried in order, and the first one that downloads wins.
DEB_FALLBACK = {
    "libtiff.so.5": (
        "http://archive.ubuntu.com/ubuntu/pool/main/t/tiff/"
        "libtiff5_4.3.0-6ubuntu0.14_amd64.deb",
        "http://archive.ubuntu.com/ubuntu/pool/main/t/tiff/"
        "libtiff5_4.3.0-6ubuntu0.13_amd64.deb",
        "http://archive.ubuntu.com/ubuntu/pool/main/t/tiff/"
        "libtiff5_4.3.0-6_amd64.deb",
    ),
}

DEFAULT_EXCLUDED = GLIBC_CORE | GRAPHICS_VENDOR


def _readelf_needed(path: Path) -> list[str]:
    """Return the DT_NEEDED entries of an ELF file."""
    return read_needed(path)


def _is_elf(path: Path) -> bool:
    from elfdeps import is_elf

    return is_elf(path)


def _ldconfig_map() -> dict[str, str]:
    """Map a soname to the absolute path of the system copy."""
    mapping: dict[str, str] = {}
    try:
        out = subprocess.run(
            ["ldconfig", "-p"], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return mapping
    for line in out.splitlines():
        if "=>" not in line:
            continue
        left, right = line.split("=>", 1)
        soname = left.strip().split()[0]
        path = right.strip().split(" (")[0]
        if soname and path.startswith("/") and soname not in mapping:
            mapping[soname] = path
    return mapping


def _ldconfig_dirs() -> list[str]:
    """The directories the operating system keeps its libraries in."""
    directories: set[str] = set()
    try:
        out = subprocess.run(
            ["ldconfig", "-p"], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return []
    for line in out.splitlines():
        if "=>" not in line:
            continue
        path = line.split("=>", 1)[1].strip().split(" (")[0]
        if not path.startswith("/"):
            continue
        parent = str(Path(path).parent)
        # The 32 bit libraries live in their own tree and would be picked up
        # by the wrong architecture.
        if parent in ("/lib32", "/usr/lib32"):
            continue
        if "i386" in parent or "i686" in parent:
            continue
        # A wrapper directory such as the one fakeroot leaves behind is not
        # a library directory and has no business in a search path.
        if not _is_library_directory(parent):
            continue
        directories.add(parent)
    return sorted(directories)


def _is_library_directory(path: str) -> bool:
    """Whether the path is one of the system's own library directories."""
    if path in ("/lib", "/lib64", "/usr/lib", "/usr/lib64", "/usr/local/lib"):
        return True
    # The multi-architecture directories, for example
    # /usr/lib/x86_64-linux-gnu.
    parts = Path(path).parts
    if len(parts) == 3 and parts[0] == "/" and parts[1] in ("lib", "usr"):
        return "-" in parts[2]
    return False


def _fetch_from_deb(soname: str, url: str, cache: Path) -> str | None:
    """Download a package and return the path of the library inside it.

    Some libraries that a plugin still needs were dropped from the current
    distribution. They are fetched from the archive so that the bundle does
    not depend on a package that is no longer installable.
    """
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / url.rsplit("/", 1)[-1]
    if not archive.is_file() or archive.stat().st_size == 0:
        # A failed download must not be cached, or the next build would try to
        # unpack an empty file and never retry the download.
        archive.unlink(missing_ok=True)
        try:
            subprocess.run(
                ["curl", "-fsSL", "--retry", "3", "-o", str(archive), url],
                check=True,
                capture_output=True,
            )
        except (OSError, subprocess.CalledProcessError):
            archive.unlink(missing_ok=True)
            return None
        if archive.stat().st_size == 0:
            archive.unlink(missing_ok=True)
            return None
    extract = cache / (archive.stem + ".root")
    if not extract.is_dir():
        result = subprocess.run(
            ["dpkg-deb", "-x", str(archive), str(extract)],
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            return None
    for path in extract.rglob(soname):
        if path.is_file():
            return str(path)
    return None


def collect_elf_files(bundle: Path) -> list[Path]:
    files = []
    for path in bundle.rglob("*"):
        if path.is_file() and not path.is_symlink() and _is_elf(path):
            files.append(path)
    return sorted(files)


def bundle_library_names(bundle: Path) -> set[str]:
    """Names of the shared libraries that already live inside the bundle."""
    names = set()
    for path in bundle.rglob("*"):
        if path.is_file() or path.is_symlink():
            names.add(path.name)
    return names


def _resolve_soname(soname: str, system: dict[str, str], cache: Path) -> str | None:
    """Find the file that provides a soname, on the system or in the archive."""
    path = system.get(soname)
    if path:
        return path
    urls = DEB_FALLBACK.get(soname)
    if not urls:
        return None
    for url in urls:
        found = _fetch_from_deb(soname, url, cache)
        if found:
            return found
    return None


def resolve_closure(
    roots: list[Path],
    inside: set[str],
    system: dict[str, str],
    excluded: set[str],
    cache: Path,
) -> tuple[set[str], list[str]]:
    """Walk the dependency graph.

    Returns the set of sonames that have to be copied into the bundle and a
    list of the sonames that could not be found at all.
    """
    wanted: set[str] = set()
    unresolved: list[str] = []
    queue = deque()
    for root in roots:
        for soname in _readelf_needed(root):
            queue.append(soname)

    seen: set[str] = set()
    while queue:
        soname = queue.popleft()
        if soname in seen:
            continue
        seen.add(soname)
        if soname in excluded or soname in inside:
            continue
        system_path = _resolve_soname(soname, system, cache)
        if not system_path:
            unresolved.append(soname)
            continue
        wanted.add(soname)
        for child in _readelf_needed(Path(system_path)):
            queue.append(child)
    return wanted, unresolved


def copy_libraries(
    wanted: set[str],
    system: dict[str, str],
    target: Path,
    graphics_target: Path,
    cache: Path,
) -> list[str]:
    """Copy the system libraries into the bundle and return what was added."""
    added = []
    for soname in sorted(wanted):
        source = _resolve_soname(soname, system, cache)
        if not source:
            continue
        directory = graphics_target if soname in GRAPHICS_DISPATCH else target
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / soname
        if destination.exists():
            continue
        # Copy the real file, not the symlink: the loader looks up the exact
        # soname, and a dangling symlink would break on another machine.
        real = Path(source).resolve()
        shutil.copy2(real, destination)
        destination.chmod(0o755)
        added.append(soname)
    return added


def remove_duplicate_links(bundle: Path) -> list[str]:
    """Remove the links that offer a library under a second name.

    PyInstaller collects the libraries of the native wheels into directories
    of their own -- ``opencv_python.libs``, ``pillow.libs`` and so on -- and
    leaves a symbolic link in ``_internal`` for each of them. Both names
    refer to the same file, so the loader may open the library through
    either of them.

    That is not harmless. ``$ORIGIN`` in a run path is the directory the
    loader opened the file *from*. A library that is opened through the
    symbolic link therefore gets a run path that points at the wrong
    directories, and does not find its own dependencies. In practice the
    application then fails with a missing ``libEGL.so.1`` or a missing XCB
    library even though both are inside the bundle.

    Removing the link leaves the library with exactly one path. Every file
    then has exactly one possible origin, the run paths are written for it,
    and the loader finds the same libraries on every machine.

    A link next to its own target is kept: it names the same directory, so
    ``$ORIGIN`` is the same either way, and some programs look the file up
    by that name.
    """

    removed: list[str] = []
    for path in sorted(bundle.rglob("*")):
        if not path.is_symlink():
            continue
        try:
            target = path.resolve()
            target.relative_to(bundle)
        except (OSError, ValueError):
            # A link that points outside the bundle is left alone.
            continue
        if not target.is_file():
            # A link to a directory is not a library alias.
            continue
        if target.parent == path.parent:
            continue
        path.unlink()
        removed.append(path.relative_to(bundle).as_posix())
    return removed


def library_directories(bundle: Path) -> list[Path]:
    """Every directory in the bundle that holds a shared library.

    PyInstaller spreads the collected libraries over several directories: the
    Python runtime and most of the wheels land in ``_internal``, the Qt
    libraries live in ``_internal/PySide6/Qt/lib`` and the plugins live in
    ``_internal/PySide6/Qt/plugins``. A file therefore has to know about all
    of them, not just the directory it sits in.
    """
    directories = set()
    for path in bundle.rglob("*"):
        if path.is_file() and not path.is_symlink() and _is_elf(path):
            directories.add(path.parent)
    return sorted(directories)


def ordered_directories(bundle: Path) -> list[Path]:
    """The bundle's library directories, in the order they have to be searched.

    Every library has exactly one path in the bundle, because
    :func:`remove_duplicate_links` has removed the symbolic links that
    offered a second one. A plain sorted order is therefore enough: the
    directory a file lives in is put first by :func:`set_runpaths`, and the
    rest only have to be found.
    """
    return library_directories(bundle)


def _relative(target: Path, start: Path) -> str | None:
    """A path from ``start`` to ``target``, relative to the file itself.

    The path has to be written as ``$ORIGIN/<something>``. A plain relative
    path would be interpreted relative to the current working directory
    instead of relative to the file that carries the run path, which would
    only work when the application is started from one particular directory.
    The loader expands ``$ORIGIN`` to the directory of the file and resolves
    the rest of the path itself.
    """
    try:
        relative = os.path.relpath(target, start)
    except ValueError:
        return None
    if relative == ".":
        return None
    return f"$ORIGIN/{relative}"


def set_runpaths(
    bundle: Path,
    library_dir: Path,
    graphics_dir: Path,
    patchelf: Path,
    system_dirs: list[str],
) -> list[str]:
    """Point every bundled ELF file at the bundle's library directories.

    ``DT_RUNPATH`` is not inherited by the dependencies of a library, so the
    path has to be set on every single file in the bundle. The path is
    relative to the file itself, because the bundle can be moved anywhere.

    The order of the entries is what makes the bundle portable and safe at
    the same time:

    1. the directory of the file itself, so that a library is found next to
       the file that needs it,
    2. the other directories of the bundle, so that a library the
       application carries is always preferred over the system's copy,
    3. the private copies of the system libraries, so that the application
       behaves the same on every machine,
    4. the operating system's own directories, so that the graphics
       dispatchers match the graphics driver of the machine,
    5. the private graphics dispatchers, which are the fallback for a
       machine that has no graphics stack at all.
    """
    directories = ordered_directories(bundle)
    changed = []
    for path in collect_elf_files(bundle):
        entries = ["$ORIGIN"]
        for directory in directories:
            if directory in (path.parent, library_dir, graphics_dir):
                continue
            relative = _relative(directory, path.parent)
            if relative:
                entries.append(relative)
        relative = _relative(library_dir, path.parent)
        if relative:
            entries.append(relative)
        for directory in system_dirs:
            if directory not in entries:
                entries.append(directory)
        relative = _relative(graphics_dir, path.parent)
        if relative and relative not in entries:
            entries.append(relative)

        # Keep what the file already had, so that a library which needs
        # something from its own build tree can still find it. A plain
        # relative path is dropped: the loader would interpret it relative
        # to the current working directory instead of relative to the file,
        # which makes the result depend on where the application is started
        # from.
        current = subprocess.run(
            [str(patchelf), "--print-rpath", str(path)],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        for entry in current.split(":"):
            if not entry or entry in entries:
                continue
            if entry.startswith("$") or entry.startswith("/"):
                entries.append(entry)

        runpath = ":".join(entries)
        if current == runpath:
            continue
        result = subprocess.run(
            [str(patchelf), "--set-rpath", runpath, str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            changed.append(str(path.relative_to(bundle)))
        else:
            print(
                f"warning: could not set the run path on {path}: "
                f"{result.stderr.strip()}",
                file=sys.stderr,
            )
    return changed


def find_patchelf(explicit: str | None) -> Path:
    if explicit:
        path = Path(explicit)
        if path.is_file():
            return path
        raise SystemExit(f"error: {explicit} is not a file")
    found = shutil.which("patchelf")
    if found:
        return Path(found)
    raise SystemExit(
        "error: patchelf was not found. Install it with 'apt-get install patchelf'."
    )


def _all_needed(roots: list[Path]) -> set[str]:
    needed: set[str] = set()
    for root in roots:
        needed.update(_readelf_needed(root))
    return needed


def _runpaths(bundle: Path, patchelf: Path) -> dict[Path, list[str]]:
    """The run path of every ELF file in the bundle."""
    runpaths: dict[Path, list[str]] = {}
    for path in collect_elf_files(bundle):
        result = subprocess.run(
            [str(patchelf), "--print-rpath", str(path)],
            capture_output=True,
            text=True,
            check=False,
        )
        runpaths[path] = [
            entry for entry in result.stdout.strip().split(":") if entry
        ]
    return runpaths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Bundle the system libraries the frozen application needs."
    )
    parser.add_argument("bundle", type=Path, help="the PyInstaller bundle directory")
    parser.add_argument(
        "--library-dir",
        type=Path,
        default=None,
        help="where to put the private copies (default: <bundle>/_internal/syslibs)",
    )
    parser.add_argument(
        "--graphics-dir",
        type=Path,
        default=None,
        help="where to put the OpenGL dispatchers (default: <bundle>/_internal/gllibs)",
    )
    parser.add_argument(
        "--patchelf", default=None, help="path to the patchelf binary"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would be bundled without changing anything",
    )
    parser.add_argument(
        "--json", action="store_true", help="write the report as JSON"
    )
    parser.add_argument(
        "--no-system-priority",
        action="store_true",
        help="prefer the bundled graphics dispatchers over the system's own",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path("/tmp/opencode/bundler-cache"),
        help="where to keep the downloaded packages",
    )
    args = parser.parse_args(argv)

    bundle = args.bundle.resolve()
    if not bundle.is_dir():
        raise SystemExit(f"error: {bundle} is not a directory")

    library_dir = (
        args.library_dir.resolve()
        if args.library_dir
        else bundle / "_internal" / "syslibs"
    )
    graphics_dir = (
        args.graphics_dir.resolve()
        if args.graphics_dir
        else bundle / "_internal" / "gllibs"
    )
    excluded = set(DEFAULT_EXCLUDED)

    # PyInstaller offers many libraries under two names. The loader may open
    # them through either one, and the run path of a library is written for
    # the directory it really lives in. Removing the second name is what
    # makes the bundle work on a machine that has no graphics libraries.
    removed_links = remove_duplicate_links(bundle)

    inside = bundle_library_names(bundle)
    system = _ldconfig_map()
    roots = collect_elf_files(bundle)
    wanted, unresolved = resolve_closure(roots, inside, system, excluded, args.cache)

    report = {
        "bundle": str(bundle),
        "library_dir": str(library_dir),
        "graphics_dir": str(graphics_dir),
        "bundled": sorted(wanted),
        "unresolved": sorted(unresolved),
        "external": sorted(GLIBC_CORE & _all_needed(roots)),
        "duplicate_links_removed": removed_links,
    }

    if args.dry_run:
        print(json.dumps(report, indent=2))
        return 1 if unresolved else 0

    patchelf = find_patchelf(args.patchelf)
    added = copy_libraries(wanted, system, library_dir, graphics_dir, args.cache)

    # The private copies are the last resort in the search path, unless the
    # caller asks for the bundled graphics dispatchers to win.
    system_dirs = [] if args.no_system_priority else _ldconfig_dirs()
    changed = set(
        set_runpaths(bundle, library_dir, graphics_dir, patchelf, system_dirs)
    )

    # Work out what is left over. After the run paths have been rewritten the
    # bundle has to be able to find everything it needs on its own.
    final_inside = bundle_library_names(bundle)
    final_roots = collect_elf_files(bundle)
    still_wanted, unresolved = resolve_closure(
        final_roots, final_inside, system, excluded, args.cache
    )
    external = sorted(GLIBC_CORE & _all_needed(final_roots))

    # The last check: walk the bundle the way the loader would and make sure
    # that every library is really inside it. A library that is only on the
    # build host would make the installer useless on another machine.
    runpaths = _runpaths(bundle, patchelf)
    stray = {
        path: relative_runpath_entries(entries)
        for path, entries in runpaths.items()
        if relative_runpath_entries(entries)
    }
    missing = missing_dependencies(bundle, runpaths=runpaths)

    report["bundled"] = sorted(wanted)
    report["files_added"] = added
    report["runpaths_changed"] = len(changed)
    report["external"] = external
    report["unresolved"] = sorted(unresolved)
    report["missing_from_bundle"] = sorted(
        f"{path.relative_to(bundle)} -> {soname}" for path, soname in missing
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Removed {len(removed_links)} duplicate librar"
            f"{'y' if len(removed_links) == 1 else 'ies'}"
        )
        print(f"Bundled {len(added)} system librar{'y' if len(added) == 1 else 'ies'}")
        for soname in added:
            where = "gllibs" if soname in GRAPHICS_DISPATCH else "syslibs"
            print(f"  + {soname} ({where})")
        print(f"Set the run path on {len(changed)} file(s)")
        print("Still provided by the operating system:")
        for soname in external:
            print(f"  = {soname}")
        if unresolved:
            print("Could not resolve:")
            for soname in unresolved:
                print(f"  ! {soname}")
        if missing:
            print("Not inside the bundle:", file=sys.stderr)
            for path, soname in missing:
                print(
                    f"  ! {path.relative_to(bundle)} needs {soname}",
                    file=sys.stderr,
                )
        if stray:
            print("Run path entries that depend on the working directory:",
                  file=sys.stderr)
            for path, entries in stray.items():
                print(
                    f"  ! {path.relative_to(bundle)}: {', '.join(entries)}",
                    file=sys.stderr,
                )
    if still_wanted:
        print(
            "error: these libraries are still missing from the bundle: "
            + ", ".join(sorted(still_wanted)),
            file=sys.stderr,
        )
    return 1 if unresolved or still_wanted or missing or stray else 0


if __name__ == "__main__":
    raise SystemExit(main())
