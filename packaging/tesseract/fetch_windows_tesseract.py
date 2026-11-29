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

"""Fetch a self-contained Windows Tesseract runtime from the MSYS2 repository.

The script downloads the MinGW-w64 build of Tesseract together with every
shared library it needs, resolves the complete DLL closure of the executable
and stages this layout::

    <output>/bin/tesseract.exe
    <output>/bin/<runtime DLLs>
    <output>/share/tessdata/eng.traineddata

Nothing has to be installed on the target machine: the DLLs sit next to the
executable, so the staged runtime is portable.

The MSYS2 packages are used because they are ordinary MinGW-w64 binaries that
run on any Windows x64 machine without a compiler and without a runtime
redistributable.  The dependency graph is resolved from the repository's own
package database, so no package manager and no root privileges are needed.

The packages are compressed with zstd, which a default Windows installation
does not have. The script therefore unpacks them with the ``zstandard``
Python module when it is installed and falls back to the ``zstd`` command
line tool otherwise; ``pip install zstandard`` is enough to make it work
everywhere.

Usage::

    python packaging/tesseract/fetch_windows_tesseract.py \\
        --output packaging/tesseract/stage-win
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import urllib.request
from pathlib import Path

MINGW_REPO = "https://repo.msys2.org/mingw/mingw64"
PACKAGE_DATABASE = f"{MINGW_REPO}/mingw64.db.tar.zst"
TRAINEDDATA_URL = (
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata"
)
DEFAULT_CACHE = Path("/tmp/opencode/msys2-cache")

# The DLLs that Windows itself provides. They are never bundled.
SYSTEM_DLLS = {
    "kernel32.dll",
    "kernelbase.dll",
    "ntdll.dll",
    "user32.dll",
    "gdi32.dll",
    "advapi32.dll",
    "shell32.dll",
    "ole32.dll",
    "oleaut32.dll",
    "ws2_32.dll",
    "wininet.dll",
    "comdlg32.dll",
    "msvcrt.dll",
    "ucrtbase.dll",
    "api-ms-win-crt-runtime-l1-1-0.dll",
    "api-ms-win-crt-stdio-l1-1-0.dll",
    "api-ms-win-crt-heap-l1-1-0.dll",
    "api-ms-win-crt-math-l1-1-0.dll",
    "api-ms-win-crt-locale-l1-1-0.dll",
    "api-ms-win-crt-string-l1-1-0.dll",
    "api-ms-win-crt-convert-l1-1-0.dll",
    "api-ms-win-crt-time-l1-1-0.dll",
    "api-ms-win-crt-filesystem-l1-1-0.dll",
    "api-ms-win-crt-environment-l1-1-0.dll",
    "api-ms-win-crt-utility-l1-1-0.dll",
    "api-ms-win-crt-multibyte-l1-1-0.dll",
    "api-ms-win-crt-private-l1-1-0.dll",
    "api-ms-win-crt-process-l1-1-0.dll",
}


def log(message: str) -> None:
    print(f"[windows-tesseract] {message}", file=sys.stderr, flush=True)


def download(url: str, target: Path) -> Path:
    """Download *url* to *target* unless the file is already there."""

    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.stat().st_size > 0:
        return target

    log(f"downloading {url.rsplit('/', 1)[-1]}")
    temporary = target.with_suffix(target.suffix + ".part")

    curl = shutil.which("curl")
    if curl:
        result = subprocess.run(
            [
                curl,
                "--fail",
                "--location",
                "--silent",
                "--show-error",
                "--retry",
                "4",
                "--retry-delay",
                "3",
                "--connect-timeout",
                "30",
                "--max-time",
                "600",
                "--output",
                str(temporary),
                url,
            ],
            check=False,
        )
        if result.returncode == 0 and temporary.exists():
            temporary.replace(target)
            return target
        temporary.unlink(missing_ok=True)

    with urllib.request.urlopen(url, timeout=300) as response:
        temporary.write_bytes(response.read())
    temporary.replace(target)
    return target


def _load_zstandard():
    """Return the ``zstandard`` module, or ``None`` when it is missing."""

    try:
        import zstandard
    except ImportError:
        return None
    return zstandard


def _write_link(destination: Path, member: tarfile.TarInfo) -> None:
    """Write one symbolic or hard link of an extracted package.

    MSYS2 packages use links as aliases, for example
    ``libcrypto-3.dll -> libcrypto-3-x64.dll``. A Windows account without the
    symbolic-link privilege cannot create them, so the alias is written as a
    copy of its target: the DLL closure is resolved by file name, so the alias
    has to exist as a real file.
    """

    link_path = destination / member.name
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.is_symlink() or link_path.exists():
        link_path.unlink()

    if member.islnk():
        # A hard link points at another member of the archive.
        source = destination / member.linkname
        if source.is_file():
            shutil.copy2(source, link_path)
        return

    try:
        os.symlink(member.linkname, link_path)
        return
    except (OSError, NotImplementedError):
        pass

    source = link_path.parent / member.linkname
    if source.is_file():
        shutil.copy2(source, link_path)


def _extract_members(tar: tarfile.TarFile, destination: Path) -> None:
    """Extract the members of *tar* into *destination*."""

    root = destination.resolve()
    for member in tar.getmembers():
        target = (destination / member.name).resolve()
        if root not in target.parents and target != root:
            log(f"warning: skipping {member.name}; it points outside the package")
            continue

        if member.isdir():
            target.mkdir(parents=True, exist_ok=True)
            continue

        if member.isfile():
            source = tar.extractfile(member)
            if source is None:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            try:
                os.chmod(target, member.mode)
            except OSError:
                pass
            continue

        if member.issym() or member.islnk():
            _write_link(destination, member)


def extract_archive(archive: Path, destination: Path) -> None:
    """Unpack a ``.pkg.tar.zst`` archive."""

    destination.mkdir(parents=True, exist_ok=True)

    module = _load_zstandard()
    if module is not None:
        # The archive is decompressed in Python, so no zstd program has to be
        # installed. This is the path that works on a bare Windows runner.
        work = destination / ".unpack"
        work.mkdir(parents=True, exist_ok=True)
        tarball = work / "package.tar"
        decompressor = module.ZstdDecompressor()
        try:
            with archive.open("rb") as compressed, tarball.open("wb") as output:
                decompressor.copy_stream(compressed, output)
            with tarfile.open(tarball, "r:*") as tar:
                _extract_members(tar, destination)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return

    zstd = shutil.which("zstd")
    if zstd:
        # The decompressor and tar are separate programs here, which is what
        # GNU tar expects when it is asked to read a .tar.zst.
        with subprocess.Popen(
            [zstd, "-d", "-q", "-c", str(archive)],
            stdout=subprocess.PIPE,
        ) as decompressor:
            subprocess.run(
                ["tar", "-xf", "-", "-C", str(destination)],
                stdin=decompressor.stdout,
                check=True,
            )
            decompressor.wait()
        return

    subprocess.run(
        ["tar", "--zstd", "-xf", str(archive), "-C", str(destination)],
        check=True,
    )


def parse_desc(path: Path) -> dict[str, str]:
    """Parse one ``desc`` file of the package database.

    A key may appear several times, for example one ``depend`` line per
    dependency. The values are joined with a space so that the caller can
    split them again.
    """

    fields: dict[str, str] = {}
    key = ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("%") and line.endswith("%"):
            key = line.strip("%").lower()
            fields.setdefault(key, "")
            continue
        if key:
            fields[key] = f"{fields[key]} {line}".strip()
    return fields


def load_database(cache: Path) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    """Return the package database and the provides map."""

    archive = download(PACKAGE_DATABASE, cache / "mingw64.db.tar.zst")
    work = cache / "db"
    if work.exists():
        shutil.rmtree(work)
    extract_archive(archive, work)

    packages: dict[str, dict[str, str]] = {}
    provides: dict[str, str] = {}
    for desc in work.glob("*/desc"):
        fields = parse_desc(desc)
        name = fields.get("name", "")
        if not name:
            continue
        packages[name] = fields
        for entry in fields.get("provides", "").split():
            provides.setdefault(entry, name)

    return packages, provides


def repo_listing() -> str:
    """Return the package listing of the MinGW-w64 repository."""

    with urllib.request.urlopen(f"{MINGW_REPO}/", timeout=120) as response:
        return response.read().decode("utf-8", "replace")


def find_package_file(name: str, version: str = "") -> str:
    """Return the file name of a package, optionally at an exact version."""

    if version:
        pattern = re.compile(
            rf'"{re.escape(name)}-{re.escape(version)}-[^"]*\.pkg\.tar\.zst"'
        )
    else:
        pattern = re.compile(
            rf'"{re.escape(name)}-[0-9][^"]*\.pkg\.tar\.zst"'
        )
    matches = sorted(set(pattern.findall(repo_listing())))
    if not matches:
        return ""
    return matches[-1].strip('"')


def package_dependencies_from_pkginfo(work: Path, name: str) -> list[str]:
    """Read the dependencies of an extracted package out of its .PKGINFO."""

    for info in work.glob("**/.PKGINFO"):
        fields = parse_desc(info)
        if fields.get("name", "") == name:
            dependencies: list[str] = []
            for key in ("depends", "depend"):
                dependencies.extend(fields.get(key, "").split())
            return dependencies
    return []


def resolve(
    packages: dict[str, dict[str, str]],
    provides: dict[str, str],
    root: str,
    extra: list[str] | None = None,
) -> tuple[list[str], list[tuple[str, str]]]:
    """Resolve the dependency closure of *root*.

    Returns the package names and the ``(name, file name)`` pairs that have to
    be downloaded.
    """

    resolved: list[str] = []
    files: list[tuple[str, str]] = []
    seen: set[str] = set()
    pending = [root]
    pending.extend(extra or [])

    while pending:
        name = pending.pop(0)
        if name in seen:
            continue

        fields = packages.get(name)
        if fields is None:
            provider = provides.get(name)
            if provider is None:
                log(f"warning: {name} is not in the package database; skipping")
                continue
            name = provider
            fields = packages.get(name)
            if fields is None or name in seen:
                continue

        seen.add(name)
        resolved.append(name)
        filename = fields.get("filename", "")
        if filename:
            files.append((name, filename))

        for dependency in fields.get("depends", "").split():
            dependency = re.split(r"[<>=]", dependency, maxsplit=1)[0]
            if not dependency:
                continue
            pending.append(dependency)

    return resolved, files


def pe_imports(path: Path) -> list[str]:
    """Return the DLL names imported by a PE image."""

    data = path.read_bytes()
    if len(data) < 0x40 or data[:2] != b"MZ":
        return []

    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe_offset : pe_offset + 4] != b"PE\0\0":
        return []

    coff = pe_offset + 4
    section_count = struct.unpack_from("<H", data, coff + 2)[0]
    optional_size = struct.unpack_from("<H", data, coff + 16)[0]
    optional = coff + 20
    magic = struct.unpack_from("<H", data, optional)[0]
    if magic == 0x20B:  # PE32+
        directories = optional + 112
    elif magic == 0x10B:  # PE32
        directories = optional + 96
    else:
        return []

    import_rva, import_size = struct.unpack_from("<II", data, directories + 8)
    if not import_rva:
        return []

    sections = []
    section_table = optional + optional_size
    for index in range(section_count):
        base = section_table + index * 40
        virtual_size = struct.unpack_from("<I", data, base + 8)[0]
        virtual_address = struct.unpack_from("<I", data, base + 12)[0]
        raw_size = struct.unpack_from("<I", data, base + 16)[0]
        raw_pointer = struct.unpack_from("<I", data, base + 20)[0]
        sections.append(
            (virtual_address, max(virtual_size, raw_size), raw_pointer)
        )

    def to_offset(rva: int) -> int | None:
        for virtual, size, raw_pointer in sections:
            if virtual <= rva < virtual + size:
                return raw_pointer + (rva - virtual)
        return None

    names: list[str] = []
    descriptor = to_offset(import_rva)
    if descriptor is None:
        return names

    while True:
        entry = data[descriptor : descriptor + 20]
        if len(entry) < 20:
            break
        name_rva = struct.unpack_from("<I", entry, 12)[0]
        if not name_rva:
            break
        offset = to_offset(name_rva)
        if offset is None:
            break
        end = data.index(b"\0", offset)
        names.append(data[offset:end].decode("ascii", "replace"))
        descriptor += 20

    return names


def dll_closure(executable: Path, search_dir: Path) -> list[Path]:
    """Return the executable and every DLL it needs, directly or indirectly."""

    # The import table keeps the case of the file name, but Windows resolves
    # imports case-insensitively, so the lookup has to be too.
    available: dict[str, Path] = {}
    for candidate in search_dir.iterdir():
        if candidate.is_file():
            available.setdefault(candidate.name.lower(), candidate)

    closure: dict[str, Path] = {}
    pending = [executable]

    while pending:
        current = pending.pop()
        key = current.name.lower()
        if key in closure:
            continue
        closure[key] = current

        for dependency in pe_imports(current):
            name = dependency.lower()
            if name in SYSTEM_DLLS:
                continue
            candidate = available.get(name)
            if candidate is not None:
                pending.append(candidate)

    return [closure[key] for key in sorted(closure)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Stage a portable Windows Tesseract runtime."
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent / "stage-win",
        help="staging directory (default: packaging/tesseract/stage-win)",
    )
    parser.add_argument(
        "--cache",
        type=Path,
        default=DEFAULT_CACHE,
        help="download cache directory",
    )
    parser.add_argument(
        "--package",
        default="mingw-w64-x86_64-tesseract-ocr",
        help="the MSYS2 package to fetch",
    )
    parser.add_argument(
        "--version",
        default="5.5.1",
        help="the Tesseract version to use (empty means the newest)",
    )
    parser.add_argument(
        "--no-language-data",
        action="store_true",
        help="do not download the English language data",
    )
    args = parser.parse_args(argv)

    output = args.output.resolve()
    cache = args.cache.resolve()
    cache.mkdir(parents=True, exist_ok=True)

    log("reading the MSYS2 package database")
    packages, provides = load_database(cache)

    root = args.package
    work = cache / "packages"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    root_file = ""
    if args.version and root == "mingw-w64-x86_64-tesseract-ocr":
        root_file = find_package_file(root, args.version)
        if not root_file:
            log(f"error: Tesseract {args.version} is not in the repository")
            return 1
        log(f"using Tesseract {args.version} ({root_file})")

    names, files = resolve(packages, provides, root)

    if root_file:
        # The database only knows the newest release, so the pinned version is
        # downloaded directly and its own dependency list is used.
        archive = download(f"{MINGW_REPO}/{root_file}", work / root_file)
        extract_archive(archive, work)
        files = [
            (name, filename) for name, filename in files if name != root
        ]
        pinned = package_dependencies_from_pkginfo(work, root)
        extra, extra_files = resolve(packages, provides, root, pinned)
        for name in extra:
            if name not in names:
                names.append(name)
        known = {name for name, _ in files}
        for name, filename in extra_files:
            if name == root or name in known:
                continue
            known.add(name)
            files.append((name, filename))

    log(f"resolved {len(names)} package(s)")

    for _, filename in files:
        archive = download(f"{MINGW_REPO}/{filename}", work / filename)
        extract_archive(archive, work)

    binary_dir = work / "mingw64" / "bin"
    executable = binary_dir / "tesseract.exe"
    if not executable.is_file():
        candidates = list(work.rglob("tesseract.exe"))
        if not candidates:
            log("error: the downloaded packages have no tesseract.exe")
            return 1
        executable = candidates[0]
        binary_dir = executable.parent

    log("resolving the DLL closure")
    closure = dll_closure(executable, binary_dir)

    staged_bin = output / "bin"
    staged_share = output / "share" / "tessdata"
    if output.exists():
        shutil.rmtree(output)
    staged_bin.mkdir(parents=True, exist_ok=True)
    staged_share.mkdir(parents=True, exist_ok=True)

    for path in closure:
        shutil.copy2(path, staged_bin / path.name)

    log(f"copied {len(closure)} file(s) into {staged_bin}")

    if not args.no_language_data:
        data = download(
            TRAINEDDATA_URL, staged_share / "eng.traineddata"
        )
        if data.stat().st_size == 0:
            log("error: the downloaded language data is empty")
            return 1

    log(f"staged runtime: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
