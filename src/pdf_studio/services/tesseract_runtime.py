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

"""Locate the optional Tesseract CLI and its language data.

The installers keep a native Tesseract build in a small, predictable tree::

    <root>/bin/tesseract[.exe]
    <root>/share/tessdata/eng.traineddata

This module finds that tree in a frozen application, in a portable
``PDF_STUDIO_HOME`` directory, or as a normal system installation.  It does
not import OCR packages or execute the Tesseract binary, so importing it is
always safe.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


__all__ = [
    "TesseractRuntime",
    "bundled_tesseract_dir",
    "describe_tesseract",
    "find_tesseract_binary",
    "find_tesseract_tessdata",
    "resolve_tesseract",
    "tesseract_search_paths",
]


@dataclass(frozen=True)
class TesseractRuntime:
    """A resolved Tesseract installation and where it came from."""

    binary: str = ""
    source: str = ""
    tessdata: str = ""
    version: str = ""

    @property
    def available(self) -> bool:
        return bool(self.binary)

    @property
    def source_label(self) -> str:
        return {
            "bundled": "bundled with the application",
            "override": "from PDF_STUDIO_HOME",
            "checkout": "from this source checkout",
            "system": "installed on this system",
        }.get(self.source, "")

    def describe(self) -> str:
        """A one-line description for the interface."""

        if not self.binary:
            return "Tesseract is not installed"
        parts = ["Tesseract"]
        if self.version:
            parts.append(self.version)
        if self.source_label:
            parts.append(self.source_label)
        return " ".join(parts)


def _is_windows() -> bool:
    return os.name == "nt" or sys.platform == "win32"


def _tesseract_executable_name() -> str:
    return "tesseract.exe" if _is_windows() else "tesseract"


def _absolute(path: Path) -> Path:
    try:
        return path.expanduser().resolve()
    except (OSError, RuntimeError):
        return path.expanduser().absolute()


def _unique_paths(paths: list[Path]) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        absolute = _absolute(path)
        key = os.path.normcase(str(absolute))
        if key in seen:
            continue
        seen.add(key)
        result.append(absolute)
    return result


def _application_resource_roots() -> list[Path]:
    """Return application-owned Tesseract roots in resolution order."""

    roots: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundle_root = Path(meipass)
        roots.extend(
            (
                bundle_root / "pdf_studio" / "tesseract",
                bundle_root / "tesseract",
            )
        )
        # In a macOS application bundle PyInstaller's resource root is
        # Contents/Resources while sys._MEIPASS points at Contents/Frameworks.
        roots.extend(
            (
                bundle_root.parent / "Resources" / "pdf_studio" / "tesseract",
                bundle_root.parent / "Resources" / "tesseract",
            )
        )

    executable = getattr(sys, "executable", "")
    if executable:
        executable_dir = Path(executable).parent
        roots.extend(
            (
                executable_dir / "pdf_studio" / "tesseract",
                executable_dir / "tesseract",
            )
        )

    # This also supports a wheel or source installation that places the native
    # runtime beside the Python package itself.
    package_root = Path(__file__).resolve().parents[1]
    roots.append(package_root / "tesseract")
    return _unique_paths(roots)


def _override_roots() -> list[Path]:
    """Return roots below the PDF Studio home override."""

    override = os.environ.get("PDF_STUDIO_HOME")
    if not override:
        return []

    home = Path(override).expanduser()
    return _unique_paths((home / "tesseract", home))


def _checkout_stage_roots() -> list[Path]:
    """Return the staging directory of a source checkout, when present.

    A developer who runs ``packaging/tesseract/build_tesseract.sh`` gets a
    runtime in ``packaging/tesseract/stage``. Finding it here means the
    application works straight from the repository without any environment
    variable being set.
    """

    package_root = Path(__file__).resolve().parents[1]
    checkout_root = package_root.parent.parent
    stage = checkout_root / "packaging" / "tesseract" / "stage"
    if not stage.is_dir():
        return []
    return [stage]


def _has_tesseract_payload(root: Path) -> bool:
    executable = root / "bin" / _tesseract_executable_name()
    tessdata = root / "share" / "tessdata"
    return executable.is_file() or tessdata.is_dir()


def _is_executable_file(path: Path) -> bool:
    if not path.is_file():
        return False
    if _is_windows():
        return True
    return os.access(path, os.X_OK)


def _system_binary() -> Path | None:
    executable = shutil.which("tesseract")
    if not executable:
        return None
    return _absolute(Path(executable))


def _system_tessdata_candidates() -> list[Path]:
    candidates: list[Path] = []

    prefix = os.environ.get("TESSDATA_PREFIX")
    if prefix:
        candidates.append(Path(prefix).expanduser())

    system_binary = _system_binary()
    if system_binary:
        binary_dir = system_binary.parent
        candidates.extend(
            (
                binary_dir / "tessdata",
                binary_dir.parent / "share" / "tessdata",
                binary_dir.parent / "share" / "tesseract-ocr" / "5" / "tessdata",
            )
        )

    if _is_windows():
        candidates.extend(
            (
                Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
                / "Tesseract-OCR"
                / "tessdata",
                Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
                / "Tesseract-OCR"
                / "tessdata",
            )
        )
    elif sys.platform == "darwin":
        candidates.extend(
            (
                Path("/opt/homebrew/share/tessdata"),
                Path("/usr/local/share/tessdata"),
                Path("/opt/homebrew/share/tesseract-ocr/5/tessdata"),
                Path("/usr/local/share/tesseract-ocr/5/tessdata"),
            )
        )
    else:
        candidates.extend(
            (
                Path("/usr/share/tesseract-ocr/5/tessdata"),
                Path("/usr/share/tesseract-ocr/4.00/tessdata"),
                Path("/usr/share/tessdata"),
                Path("/usr/local/share/tessdata"),
                Path("/usr/local/share/tesseract-ocr/5/tessdata"),
            )
        )

    candidates.extend((Path(sys.prefix) / "share" / "tessdata",))
    return _unique_paths(candidates)


def _tessdata_candidates() -> list[Path]:
    candidates: list[Path] = []

    for root in _application_resource_roots():
        candidates.append(root / "share" / "tessdata")
    for root in _override_roots():
        candidates.append(root / "share" / "tessdata")

    # An explicit TESSDATA_PREFIX is a deliberate choice by the user, so it
    # outranks a runtime that was merely discovered.
    prefix = os.environ.get("TESSDATA_PREFIX")
    if prefix:
        candidates.append(Path(prefix).expanduser())

    for root in _checkout_stage_roots():
        candidates.append(root / "share" / "tessdata")

    # A conventional portable layout may keep the language files directly in
    # PDF_STUDIO_HOME rather than in a nested tesseract directory.
    override = os.environ.get("PDF_STUDIO_HOME")
    if override:
        candidates.append(Path(override).expanduser() / "tessdata")

    candidates.extend(_system_tessdata_candidates())
    return _unique_paths(candidates)


def bundled_tesseract_dir() -> Path | None:
    """Return the application-bundled Tesseract root, if one is present."""

    for root in _application_resource_roots():
        if _has_tesseract_payload(root):
            return root
    return None


def resolve_tesseract() -> TesseractRuntime:
    """Resolve the Tesseract runtime and record where it came from.

    Application resources are preferred over a ``PDF_STUDIO_HOME`` override,
    which is preferred over a runtime staged in a source checkout, which is
    preferred over a Tesseract installation found on ``PATH``.
    """

    executable_name = _tesseract_executable_name()

    for source, roots in (
        ("bundled", _application_resource_roots()),
        ("override", _override_roots()),
        ("checkout", _checkout_stage_roots()),
    ):
        for root in roots:
            executable = root / "bin" / executable_name
            if _is_executable_file(executable):
                return TesseractRuntime(
                    binary=str(_absolute(executable)),
                    source=source,
                )

    system_binary = _system_binary()
    if system_binary is not None:
        return TesseractRuntime(binary=str(system_binary), source="system")
    return TesseractRuntime()


def find_tesseract_binary() -> str | None:
    """Return an absolute Tesseract executable path, or ``None``."""

    return resolve_tesseract().binary or None


def find_tesseract_tessdata() -> Path | None:
    """Return the first tessdata directory containing ``eng.traineddata``."""

    for candidate in _tessdata_candidates():
        if (candidate / "eng.traineddata").is_file():
            return candidate
    return None


@lru_cache(maxsize=4)
def _read_version(binary: str) -> str:
    """Return the version string the binary reports, e.g. ``5.5.1``."""

    try:
        proc = subprocess.run(
            [binary, "--version"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    output = f"{proc.stdout}\n{proc.stderr}"
    match = re.search(r"tesseract\s+v?([0-9][0-9A-Za-z.\-]*)", output, re.IGNORECASE)
    return match.group(1) if match else ""


def describe_tesseract() -> TesseractRuntime:
    """Resolve the runtime and read its version.

    The version is read once per binary path. It is used in the interface so
    the user can see that a real, specific Tesseract build is in use.
    """

    runtime = resolve_tesseract()
    if not runtime.binary:
        return runtime
    version = _read_version(runtime.binary)
    tessdata = find_tesseract_tessdata()
    return TesseractRuntime(
        binary=runtime.binary,
        source=runtime.source,
        tessdata=str(tessdata) if tessdata else "",
        version=version,
    )


def tesseract_search_paths() -> list[str]:
    """Return existing tessdata directories in resolution order."""

    paths: list[str] = []
    seen: set[str] = set()
    for candidate in _tessdata_candidates():
        if not candidate.is_dir():
            continue
        key = os.path.normcase(str(candidate))
        if key in seen:
            continue
        seen.add(key)
        paths.append(str(candidate))
    return paths
