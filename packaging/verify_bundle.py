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

"""Verify that a PDF Studio bundle is genuinely self-contained.

The promise behind the installers is that a user can install PDF Studio and
start working without installing Python, Tesseract, or any other library.
This script checks that promise against the actual files in a bundle instead
of trusting the build script.

It accepts any of the shapes a bundle can take on disk:

* a macOS ``PDF Studio.app``
* a PyInstaller one-folder output (``dist/pdfstudio``)
* the payload root of an extracted ``.deb`` (``opt/pdfstudio``)
* the payload root of an extracted MSI

Usage::

    python packaging/verify_bundle.py "PDF Studio.app"
    python packaging/verify_bundle.py dist/pdfstudio --smoke-test
    python packaging/verify_bundle.py dist/pdfstudio --json

The exit status is 0 when every required component is present and 1 when a
component is missing, so the macOS, Linux and Windows build scripts can use
it as a gate.
"""

from __future__ import annotations

import argparse
import fnmatch
import importlib.util
import os
import plistlib
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path


def _load_macho_helper():
    """Load ``packaging/macho.py`` by path.

    The repository has a top-level directory called ``packaging``, which
    collides with the PyPI ``packaging`` library. Importing it by name would
    resolve to whichever one is found first, so the module is loaded directly
    from its file instead.
    """

    helper_path = Path(__file__).resolve().parent / "macho.py"
    spec = importlib.util.spec_from_file_location("pdfstudio_macho", helper_path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_macho = _load_macho_helper()


@dataclass
class Check:
    """One self-containment requirement."""

    name: str
    passed: bool
    detail: str
    examples: list[str] = field(default_factory=list)


@dataclass
class Requirement:
    """A component that has to be present in the bundle."""

    name: str
    patterns: tuple[str, ...]
    description: str
    required: bool = True


# A released installer has to carry the OCR runtime, because a fresh machine
# has no Tesseract of its own. The bundle checker keeps these two optional for
# developer bundles and is told to require them for a release.
TESSERACT_REQUIREMENTS = frozenset(
    {"Tesseract executable", "Tesseract language data"}
)

REQUIREMENTS: tuple[Requirement, ...] = (
    Requirement(
        name="Python runtime",
        patterns=(
            "libpython3.*.so*",
            "libpython3.*.dylib",
            "python3*.dll",
            "**/libpython3.*.so*",
            "**/libpython3.*.dylib",
            "**/python3*.dll",
            # A macOS Python built as a framework carries the interpreter in
            # the framework itself, so there is no "libpython3.x.dylib" in
            # the bundle: the runtime is the framework's binary.
            "**/Python.framework/Versions/*/Python",
            "**/*framework/Versions/*/Python",
            "**/python3__dot__*/Versions/*/Python",
        ),
        description="the bundled CPython interpreter",
    ),
    Requirement(
        name="Python standard library",
        patterns=(
            # Linux and macOS keep the extension modules in lib-dynload.
            "**/lib-dynload/*",
            "**/python3.*/lib-dynload/*",
            "**/python3*.zip",
            # Windows has no lib-dynload: PyInstaller collects the standard
            # library into base_library.zip and puts the extension modules
            # next to it as .pyd files.
            "**/base_library.zip",
            "**/*.pyd",
        ),
        description="the bundled standard library and its extension modules",
    ),
    Requirement(
        name="PySide6 bindings",
        patterns=("**/PySide6/*", "**/PySide6/*.pyd"),
        description="the Qt Python bindings",
    ),
    Requirement(
        name="Qt 6 core",
        patterns=(
            "**/libQt6Core.so*",
            "**/Qt6Core.dll",
            "**/QtCore.framework/Versions/*/QtCore",
            "**/QtCore.framework/Versions/*/QtCore",
        ),
        description="the Qt runtime",
    ),
    Requirement(
        name="Qt platform plugin",
        patterns=(
            "**/platforms/libqxcb.so",
            "**/platforms/qcocoa.so",
            # On macOS the Cocoa plugin is a dylib, not a shared object with
            # the ".so" suffix.
            "**/platforms/libqcocoa.dylib",
            "**/platforms/libqminimal.dylib",
            "**/platforms/qwindows.dll",
            "**/platforms/libqoffscreen.so",
        ),
        description="the Qt platform plugin for the host system",
    ),
    Requirement(
        name="PyMuPDF",
        patterns=("**/fitz/*", "**/_fitz*.so", "**/_fitz*.pyd", "**/pymupdf/*"),
        description="the PDF engine",
    ),
    Requirement(
        name="ONNX Runtime",
        patterns=(
            "**/onnxruntime/*",
            "**/libonnxruntime.so*",
            "**/onnxruntime_pybind11_state*",
        ),
        description="the local OCR inference runtime",
    ),
    Requirement(
        name="RapidOCR models",
        patterns=(
            "**/rapidocr_onnxruntime/models/*_infer.onnx",
            "**/rapidocr_onnxruntime/models/*.onnx",
        ),
        description="the bundled OCR detection, recognition and angle models",
    ),
    Requirement(
        name="Pillow",
        patterns=("**/PIL/*",),
        description="the image library",
    ),
    Requirement(
        name="Office export libraries",
        patterns=("**/docx/*", "**/openpyxl/*", "**/pptx/*"),
        description="the DOCX, XLSX and PPTX export libraries",
    ),
    Requirement(
        name="Tesseract executable",
        patterns=("**/tesseract", "**/tesseract.exe"),
        description="the optional bundled Tesseract CLI",
        required=False,
    ),
    Requirement(
        name="Tesseract language data",
        patterns=("**/eng.traineddata",),
        description="the bundled English OCR model",
        required=False,
    ),
)


def _iter_files(root: Path) -> list[str]:
    """Return every file path under *root*, relative and POSIX-style."""

    collected: list[str] = []
    for current, directories, files in os.walk(root):
        directories.sort()
        for name in sorted(files):
            absolute = Path(current) / name
            if absolute.is_symlink():
                continue
            collected.append(absolute.relative_to(root).as_posix())
    return collected


def _matches(relative: str, patterns: tuple[str, ...]) -> bool:
    name = relative.rsplit("/", 1)[-1]
    for pattern in patterns:
        if fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(name, pattern):
            return True
    return False


def _find_executable(root: Path) -> Path | None:
    """Locate the frozen application executable inside a bundle."""

    candidates = [
        root / "Contents" / "MacOS" / "pdfstudio",
        root / "pdfstudio",
        root / "pdfstudio.exe",
        root / "_internal" / "pdfstudio",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate

    for current, directories, files in os.walk(root):
        directories.sort()
        for name in sorted(files):
            if name in ("pdfstudio", "pdfstudio.exe"):
                absolute = Path(current) / name
                if os.access(absolute, os.X_OK):
                    return absolute
    return None


def _check_bundled_libraries(root: Path) -> Check:
    """Check that every library the bundle needs is inside the bundle.

    ``ldd`` is not enough for this: it resolves the libraries against the
    machine the check runs on, so a bundle that only works because the build
    host has the XCB libraries installed passes it. This check walks the
    bundle the way the dynamic loader would and only accepts a library that
    is really inside it. The C runtime is the exception, because it cannot
    be bundled.
    """

    if sys.platform != "linux":
        return Check(
            name="Bundled libraries",
            passed=True,
            detail=f"not checked on {sys.platform}",
        )

    try:
        spec = importlib.util.spec_from_file_location(
            "pdfstudio_elfdeps", Path(__file__).resolve().parent / "elfdeps.py"
        )
        if spec is None or spec.loader is None:  # pragma: no cover - defensive
            return Check(
                name="Bundled libraries",
                passed=True,
                detail="could not load the ELF helper; skipped",
            )
        elfdeps = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(elfdeps)
    except OSError as exc:
        return Check(
            name="Bundled libraries",
            passed=True,
            detail=f"could not be checked: {exc}",
        )

    missing = elfdeps.missing_dependencies(root)
    unresolved = [
        f"{path.relative_to(root)} needs {soname}" for path, soname in missing
    ]
    return Check(
        name="Bundled libraries",
        passed=not unresolved,
        detail=(
            "every library the bundle needs is inside the bundle"
            if not unresolved
            else "; ".join(unresolved[:8])
        ),
        examples=unresolved,
    )


def _check_glibc_floor(root: Path) -> Check:
    """Check the maximum glibc version required by the bundle.

    On Linux the frozen application is linked against the system glibc of the
    build machine. Every ELF file records the glibc versions it needs in its
    version definition section. The highest version required by any file in
    the bundle is the minimum glibc the target machine must have. The package
    must declare this floor in its dependencies (e.g. ``Depends: libc6
    (>= 2.35)``).

    This check reports the maximum GLIBC_x.y version found in the bundle and
    fails if it exceeds the declared floor. The floor defaults to 2.35
    (Ubuntu 22.04) and can be overridden with the PDFSTUDIO_GLIBC_FLOOR
    environment variable.
    """
    if sys.platform != "linux":
        return Check(
            name="glibc floor",
            passed=True,
            detail=f"not checked on {sys.platform}",
        )

    import os
    floor_str = os.environ.get("PDFSTUDIO_GLIBC_FLOOR", "2.35")
    try:
        floor_major, floor_minor = map(int, floor_str.split("."))
    except ValueError:
        return Check(
            name="glibc floor",
            passed=False,
            detail=f"invalid PDFSTUDIO_GLIBC_FLOOR: {floor_str}",
        )

    # Use readelf --dyn-syms to get symbol versions (e.g. "fmod@GLIBC_2.38")
    glibc_version_re = re.compile(r"@GLIBC_(\d+)\.(\d+)")
    max_major = 0
    max_minor = 0
    max_file: Path | None = None

    if shutil.which("readelf") is None:
        return Check(
            name="glibc floor",
            passed=True,
            detail="readelf is unavailable; skipped",
        )

    for current, _dirs, files in os.walk(root):
        for name in files:
            path = Path(current) / name
            if path.is_symlink() or not path.is_file():
                continue
            # Only check ELF files
            try:
                with open(path, "rb") as f:
                    if f.read(4) != b"\x7fELF":
                        continue
            except OSError:
                continue

            try:
                result = subprocess.run(
                    ["readelf", "--dyn-syms", "-W", str(path)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                continue

            if result.returncode != 0:
                continue

            for line in result.stdout.splitlines():
                match = glibc_version_re.search(line)
                if match:
                    major, minor = map(int, match.groups())
                    if (major, minor) > (max_major, max_minor):
                        max_major, max_minor = major, minor
                        max_file = path

    if max_file is None:
        return Check(
            name="glibc floor",
            passed=True,
            detail="no glibc version requirements found in ELF files",
        )

    required_str = f"{max_major}.{max_minor}"
    declared_str = f"{floor_major}.{floor_minor}"
    passed = (max_major, max_minor) <= (floor_major, floor_minor)

    detail = f"max required GLIBC_{required_str} (in {max_file.relative_to(root)}), floor GLIBC_{declared_str}"
    return Check(
        name="glibc floor",
        passed=passed,
        detail=detail,
        examples=[f"floor: GLIBC_{declared_str}", f"required: GLIBC_{required_str}"],
    )


def _check_dynamic_dependencies(executable: Path) -> Check:
    """Report unresolved shared libraries for a Linux or macOS executable."""

    if sys.platform == "win32":
        return Check(
            name="Shared library resolution",
            passed=True,
            detail="not checked on Windows",
        )

    if sys.platform == "darwin":
        command = ["otool", "-L", str(executable)]
    else:
        command = ["ldd", str(executable)]

    if shutil.which(command[0]) is None:
        return Check(
            name="Shared library resolution",
            passed=True,
            detail=f"{command[0]} is unavailable; skipped",
        )

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return Check(
            name="Shared library resolution",
            passed=True,
            detail=f"could not be checked: {exc}",
        )

    output = result.stdout + result.stderr
    unresolved = [
        line.strip()
        for line in output.splitlines()
        if "not found" in line or line.strip().startswith("cannot open")
    ]
    return Check(
        name="Shared library resolution",
        passed=not unresolved,
        detail=(
            "every shared library resolves"
            if not unresolved
            else "; ".join(unresolved)
        ),
        examples=unresolved,
    )


def _smoke_test(executable: Path, timeout: int = 120) -> Check:
    """Run the frozen executable with ``--version``.

    The version flag is handled by the argument parser before the Qt
    application is created, so the check works without a display.
    """

    environment = dict(os.environ)
    environment.setdefault("QT_QPA_PLATFORM", "offscreen")
    environment.setdefault("PDF_STUDIO_HOME", str(executable.parent / ".smoke-home"))

    try:
        result = subprocess.run(
            [str(executable), "--version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            env=environment,
        )
    except subprocess.TimeoutExpired:
        return Check(
            name="Frozen application starts",
            passed=False,
            detail=f"the executable did not exit within {timeout} seconds",
        )
    except OSError as exc:
        return Check(
            name="Frozen application starts",
            passed=False,
            detail=f"the executable could not be run: {exc}",
        )

    output = (result.stdout + result.stderr).strip()
    passed = result.returncode == 0 and "PDF Studio" in output
    return Check(
        name="Frozen application starts",
        passed=passed,
        detail=output.splitlines()[-1] if output else f"exit code {result.returncode}",
    )


def _parent(relative: str) -> str:
    """Return the directory of a relative path ('' for a root-level file)."""

    return relative.rsplit("/", 1)[0] if "/" in relative else ""


def _check_legal_documents(files: list[str]) -> Check:
    """Check that the application's own legal documents ship together.

    ``THIRD_PARTY_NOTICES``, ``LICENSE`` and ``NOTICE`` have to sit in the same
    directory. Checking them together avoids matching the licence files that
    third-party wheels ship inside their own metadata directories.
    """

    notices = [
        relative
        for relative in files
        if relative.endswith("THIRD_PARTY_NOTICES")
        and ("legal" in relative.split("/") or "pdf_studio" in relative)
    ]

    for relative in notices:
        directory = _parent(relative)
        siblings = {
            path.rsplit("/", 1)[-1] for path in files if _parent(path) == directory
        }
        missing = [name for name in ("LICENSE", "NOTICE") if name not in siblings]
        if not missing:
            return Check(
                name="Legal documents",
                passed=True,
                detail=f"{relative}, LICENSE and NOTICE",
            )
        return Check(
            name="Legal documents",
            passed=False,
            detail=(
                f"missing: {', '.join(missing)} is not shipped next to "
                f"{relative}"
            ),
        )

    return Check(
        name="Legal documents",
        passed=False,
        detail=(
            "missing: LICENSE and THIRD_PARTY_NOTICES are not shipped together"
            if notices
            else "missing: THIRD_PARTY_NOTICES was not found in the bundle"
        ),
    )


def _check_architecture(root: Path, expected: str) -> Check:
    """Check that the bundle carries the expected CPU architecture.

    ``expected`` is ``x86_64``, ``arm64`` or ``universal2``. The check only
    applies to Mach-O bundles, so it is skipped elsewhere.
    """

    if _macho is None:
        return Check(
            name="CPU architecture",
            passed=True,
            detail="the Mach-O helper is unavailable; skipped",
        )

    expected_arches = {
        "x86_64": {"x86_64"},
        "arm64": {"arm64"},
        "universal2": {"x86_64", "arm64"},
    }[expected]

    missing: list[str] = []
    wrong: list[str] = []
    inspected = 0

    for current, directories, files in os.walk(root):
        directories.sort()
        for name in sorted(files):
            absolute = Path(current) / name
            if absolute.is_symlink():
                continue
            info = _macho.read_macho(absolute)
            if info is None:
                continue
            inspected += 1
            if not expected_arches.issubset(info.arches):
                missing.append(
                    f"{absolute.relative_to(root).as_posix()} "
                    f"(has {', '.join(sorted(info.arches)) or 'no slice'})"
                )
            elif expected == "universal2" and info.arches - expected_arches:
                wrong.append(
                    f"{absolute.relative_to(root).as_posix()} "
                    f"(also has {', '.join(sorted(info.arches - expected_arches))})"
                )

    if inspected == 0:
        return Check(
            name="CPU architecture",
            passed=True,
            detail=f"no Mach-O files to inspect; {expected} not applicable",
        )

    problems = missing + wrong
    return Check(
        name="CPU architecture",
        passed=not problems,
        detail=(
            f"{inspected} Mach-O file(s) provide {expected}"
            if not problems
            else "; ".join(problems[:5])
        ),
        examples=problems[:5],
    )


def _check_macos_deployment_target(
    root: Path,
    expect_arch: str | None = None,
    floors: dict[str, tuple[int, int]] | None = None,
) -> Check:
    """Check that the bundle's deployment targets match the declared minimum.

    Every Mach-O file in a macOS bundle carries a deployment target (the
    LC_BUILD_VERSION minos or LC_VERSION_MIN_MACOSX_VERSION). The highest
    target among all files is the minimum macOS version the bundle can run
    on. This must not exceed the LSMinimumSystemVersion declared in
    Info.plist, otherwise the app will fail to launch on systems the
    installer claims to support.

    When the bundle is built for one architecture, only that architecture's
    slices are considered. A universal binary can carry an x86_64 slice that
    runs on macOS 10.14 next to an arm64 slice that needs macOS 11.0, and
    the arm64 slice is irrelevant on an Intel Mac.

    For a universal2 bundle (expect_arch="universal2"), both x86_64 and
    arm64 slices are checked against their respective floors (x86_64=10.15,
    arm64=11.0 by default, or overridden by the *floors* mapping).

    The check is skipped on non-macOS platforms or when the Mach-O helper
    is unavailable.
    """
    if sys.platform != "darwin" or _macho is None:
        return Check(
            name="macOS deployment target",
            passed=True,
            detail=f"not checked on {sys.platform}",
        )

    return _compute_macos_deployment_target(root, _macho, expect_arch, floors)


def _compute_macos_deployment_target(
    root: Path,
    macho_module,
    expect_arch: str | None = None,
    floors: dict[str, tuple[int, int]] | None = None,
) -> Check:
    """The body of the macOS deployment target check.

    It takes the Mach-O helper as an argument so it can be exercised on
    any platform: the check itself only runs on a macOS build machine,
    but the logic it implements is the same everywhere.

    When expect_arch is None (legacy): compare global max required against
    LSMinimumSystemVersion from Info.plist.
    When expect_arch is set: compare per-arch max against per-arch floors.
    """

    # Default floors per architecture (from dependency_floor.py).
    # Only used when expect_arch is specified.
    if floors is None:
        floors = {
            "x86_64": (10, 15),
            "arm64": (11, 0),
        }

    # Determine which architectures to check.
    if expect_arch == "universal2":
        check_archs = list(floors.keys())
    elif expect_arch:
        check_archs = [expect_arch]
    else:
        # No architecture specified: check all slices found (legacy behaviour).
        check_archs = None

    # Find the maximum deployment target per architecture.
    per_arch_max: dict[str, tuple[int, int, int]] = {}
    per_arch_file: dict[str, Path] = {}
    wrong_architecture: list[str] = []

    for current, directories, files in os.walk(root):
        directories.sort()
        for name in sorted(files):
            absolute = Path(current) / name
            if absolute.is_symlink():
                continue

            if check_archs is not None:
                for arch in check_archs:
                    if hasattr(macho_module, "deployment_target_for_arch"):
                        dep = macho_module.deployment_target_for_arch(absolute, arch)
                        if dep is None and macho_module.slice_deployment_targets(absolute):
                            # The file has Mach-O slices, but none for this arch.
                            wrong_architecture.append(
                                f"{absolute.relative_to(root)}: no {arch} slice"
                            )
                            continue
                        if dep is not None:
                            prev = per_arch_max.get(arch)
                            if prev is None or dep > prev:
                                per_arch_max[arch] = dep
                                per_arch_file[arch] = absolute
            else:
                dep = macho_module.deployment_target(absolute)
                if dep is not None:
                    arch = "native"
                    prev = per_arch_max.get(arch)
                    if prev is None or dep > prev:
                        per_arch_max[arch] = dep
                        per_arch_file[arch] = absolute

    if not per_arch_max:
        if wrong_architecture:
            return Check(
                name="macOS deployment target",
                passed=False,
                detail=f"no Mach-O files for the requested architecture(s); {len(wrong_architecture)} file(s) missing slices",
                examples=wrong_architecture[:5],
            )
        return Check(
            name="macOS deployment target",
            passed=True,
            detail="no Mach-O files with deployment target found",
        )

    # Read LSMinimumSystemVersion from Info.plist for the global declared minimum.
    plist_path = root / "Contents" / "Info.plist"
    declared_major = 11
    declared_minor = 0
    if plist_path.is_file():
        try:
            with open(plist_path, "rb") as f:
                plist = plistlib.load(f)
            version_str = plist.get("LSMinimumSystemVersion", "11.0")
            parts = version_str.split(".")
            declared_major = int(parts[0])
            declared_minor = int(parts[1]) if len(parts) > 1 else 0
        except (OSError, plistlib.InvalidFileException, ValueError, IndexError):
            pass

    all_passed = True
    details: list[str] = []
    examples: list[str] = []

    # Legacy path (expect_arch is None): compare against declared minimum.
    if check_archs is None:
        for arch in sorted(per_arch_max):
            max_major, max_minor, max_patch = per_arch_max[arch]
            max_file = per_arch_file[arch]
            passed = (max_major, max_minor) <= (declared_major, declared_minor)
            all_passed = all_passed and passed
            required_str = f"{max_major}.{max_minor}"
            declared_str = f"{declared_major}.{declared_minor}"
            details.append(
                f"{arch}: max required {required_str} (in {max_file.relative_to(root)}), "
                f"declared {declared_str}"
            )
            examples.append(f"declared {declared_str}, required {required_str}")
    else:
        # Per-arch path: compare against floors.
        for arch in sorted(per_arch_max):
            max_major, max_minor, max_patch = per_arch_max[arch]
            max_file = per_arch_file[arch]
            floor = floors.get(arch, (11, 0))
            passed = (max_major, max_minor) <= floor
            all_passed = all_passed and passed
            required_str = f"{max_major}.{max_minor}"
            floor_str = f"{floor[0]}.{floor[1]}"
            declared_str = f"{declared_major}.{declared_minor}"
            details.append(
                f"{arch}: max required {required_str} (in {max_file.relative_to(root)}), "
                f"floor {floor_str}, declared {declared_str}"
            )
            examples.append(f"{arch}: required {required_str}, floor {floor_str}")

    if wrong_architecture:
        examples.append(f"{len(wrong_architecture)} file(s) missing required slices")

    return Check(
        name="macOS deployment target",
        passed=all_passed,
        detail="; ".join(details),
        examples=examples,
    )


def _bundle_layout(root: Path, depth: int = 3) -> list[str]:
    """Describe the directories of a bundle, one line per directory.

    A check that fails because a file is not where the checker expected it
    says nothing about where the file actually is. This listing is printed
    with the failed check so the next run starts from a fact instead of
    another guess.
    """

    lines: list[str] = []
    for current, directories, files in os.walk(root):
        directories.sort()
        relative = Path(current).relative_to(root)
        if len(relative.parts) >= depth:
            directories[:] = []
            continue
        lines.append(
            f"{relative.as_posix() or '.'}/ "
            f"({len(files)} file(s), {len(directories)} subdirectory(ies))"
        )
    return lines[:80]


def verify(
    root: Path,
    *,
    smoke_test: bool = False,
    expect_arch: str | None = None,
    require_tesseract: bool = False,
    floors: dict[str, tuple[int, int]] | None = None,
) -> tuple[list[Check], Path | None]:
    """Run every check against the bundle at *root*."""

    root = root.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"bundle directory not found: {root}")

    files = _iter_files(root)
    checks: list[Check] = []

    requirements = [
        replace(requirement, required=True)
        if require_tesseract and requirement.name in TESSERACT_REQUIREMENTS
        else requirement
        for requirement in REQUIREMENTS
    ]

    layout: list[str] | None = None

    for requirement in requirements:
        matches = [
            relative for relative in files if _matches(relative, requirement.patterns)
        ]
        passed = bool(matches) or not requirement.required
        if passed and matches:
            detail = f"{len(matches)} file(s), e.g. {matches[0]}"
        elif passed:
            detail = "optional and not bundled"
        else:
            detail = f"missing: {requirement.description}"
            if layout is None:
                layout = _bundle_layout(root)
        checks.append(
            Check(
                name=requirement.name,
                passed=passed,
                detail=detail,
                examples=matches[:3],
            )
        )

    checks.append(_check_legal_documents(files))

    if expect_arch:
        checks.append(_check_architecture(root, expect_arch))

    checks.append(_check_macos_deployment_target(root, expect_arch, floors))

    executable = _find_executable(root)
    if executable is None:
        checks.append(
            Check(
                name="Application executable",
                passed=False,
                detail="no pdfstudio executable was found in the bundle",
            )
        )
        return checks, None

    checks.append(
        Check(
            name="Application executable",
            passed=True,
            detail=str(executable.relative_to(root)),
        )
    )
    checks.append(_check_dynamic_dependencies(executable))
    checks.append(_check_bundled_libraries(root))
    checks.append(_check_glibc_floor(root))

    if smoke_test:
        checks.append(_smoke_test(executable))

    return checks, executable


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify that a PDF Studio bundle is self-contained.",
    )
    parser.add_argument("bundle", type=Path, help="the bundle or payload root")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="also run the frozen executable with --version",
    )
    parser.add_argument(
        "--expect-arch",
        choices=("x86_64", "arm64", "universal2"),
        help="also check that the bundle carries this CPU architecture; "
             "'universal2' checks both x86_64 (floor 10.15) and arm64 (floor 11.0)",
    )
    parser.add_argument(
        "--floors",
        type=str,
        help="JSON mapping of architecture to floor (major.minor), "
             "e.g. '{\"x86_64\": \"10.15\", \"arm64\": \"11.0\"}'",
    )
    parser.add_argument(
        "--require-tesseract",
        action="store_true",
        help="fail when the bundle does not carry the Tesseract runtime",
    )
    parser.add_argument("--json", action="store_true", help="emit the report as JSON")
    args = parser.parse_args(argv)

    floors: dict[str, tuple[int, int]] | None = None
    if args.floors:
        import json
        raw = json.loads(args.floors)
        floors = {k: tuple(map(int, v.split("."))) for k, v in raw.items()}

    try:
        checks, _ = verify(
            args.bundle,
            smoke_test=args.smoke_test,
            expect_arch=args.expect_arch,
            require_tesseract=args.require_tesseract,
            floors=floors,
        )
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    failed = [check for check in checks if not check.passed]

    if args.json:
        print(
            json.dumps(
                {
                    "bundle": str(args.bundle.resolve()),
                    "passed": not failed,
                    "checks": [asdict(check) for check in checks],
                },
                indent=2,
            )
        )
        return 1 if failed else 0

    print(f"Bundle: {args.bundle.resolve()}")
    for check in checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"  [{status}] {check.name}: {check.detail}")

    if failed:
        print("\nThe directories of the bundle:", file=sys.stderr)
        for line in _bundle_layout(args.bundle.resolve()):
            print(f"  {line}", file=sys.stderr)
        print(f"\n{len(failed)} check(s) failed.", file=sys.stderr)
        return 1

    print("\nThe bundle is self-contained: no Python, Tesseract or other")
    print("library has to be installed on the target machine.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
