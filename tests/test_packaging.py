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

"""Tests for the packaging helpers.

The installer tooling has to work on machines that are not the build machine,
so the Mach-O parsing and the universal2 merge are exercised against
synthetic files instead of real application bundles.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"


def _load(module_name: str, path: Path):
    """Load a packaging module by path.

    The repository has a top-level directory called ``packaging`` that
    collides with the PyPI ``packaging`` library, so the modules are loaded
    from their file instead of by name.
    """

    spec = importlib.util.spec_from_file_location(module_name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


macho = _load("pdfstudio_test_macho", PACKAGING / "macho.py")
verify_bundle = _load("pdfstudio_test_verify", PACKAGING / "verify_bundle.py")
elfdeps = _load("pdfstudio_test_elfdeps", PACKAGING / "elfdeps.py")
bundle_system_libs = _load(
    "pdfstudio_test_bundle_system_libs",
    PACKAGING / "linux" / "bundle_system_libs.py",
)
merge_universal2 = _load(
    "pdfstudio_test_merge", PACKAGING / "macos" / "merge_universal2.py"
)
write_checksums = _load(
    "pdfstudio_test_checksums", PACKAGING / "write_checksums.py"
)
write_release_notes = _load(
    "pdfstudio_test_release_notes", PACKAGING / "write_release_notes.py"
)
install_runtime_packages = _load(
    "pdfstudio_test_install_runtime_packages",
    PACKAGING / "ci" / "install_runtime_packages.py",
)


# ---------------------------------------------------------------------------
# Synthetic Mach-O files
# ---------------------------------------------------------------------------

MH_MAGIC_64 = 0xFEEDFACF
FAT_MAGIC = 0xCAFEBABE

CPU_TYPE_X86_64 = 0x01000007
CPU_TYPE_ARM64 = 0x0100000C


def _thin_macho(cputype: int, payload: bytes = b"payload") -> bytes:
    """Build a minimal 64-bit thin Mach-O header."""

    header = struct.pack(
        "<IiiIIIII",
        MH_MAGIC_64,
        cputype,
        3,
        6,  # MH_EXECUTE
        0,  # ncmds
        0,  # sizeofcmds
        0,  # flags
        0,  # reserved
    )
    return header + payload


def _fat_macho(entries: list[tuple[int, bytes]]) -> bytes:
    """Build a fat Mach-O file containing the given architecture slices."""

    header_size = 8 + len(entries) * 20
    offset = header_size
    slices = []
    table = struct.pack(">II", FAT_MAGIC, len(entries))
    for cputype, payload in entries:
        table += struct.pack(">iiIII", cputype, 3, offset, len(payload), 14)
        slices.append(payload)
        offset += len(payload)
    return table + b"".join(slices)


def _macho_with_build_version(cputype: int, major: int, minor: int, patch: int = 0) -> bytes:
    """Build a thin Mach-O with an LC_BUILD_VERSION load command.

    The version is encoded as (major << 16) | (minor << 8) | patch.
    Platform 1 = macOS.
    """

    is_64 = cputype & 0x01000000
    MH_MAGIC_64 = 0xFEEDFACF
    MH_MAGIC = 0xFEEDFACE
    LC_BUILD_VERSION = 0x32

    # Mach header
    if is_64:
        header = struct.pack(
            "<IIIIIIII",
            MH_MAGIC_64,
            cputype,
            3,  # cpusubtype
            3,  # MH_EXECUTE
            2,  # ncmds: segment + build_version
            80,  # sizeofcmds
            0,  # flags
            0,  # reserved
        )
    else:
        header = struct.pack(
            "<IIIIIII",
            MH_MAGIC,
            cputype,
            3,  # cpusubtype
            3,  # MH_EXECUTE
            2,  # ncmds
            72,  # sizeofcmds
            0,  # flags
        )

    # Minimal segment command (empty)
    if is_64:
        seg_cmd = struct.pack(
            "<II16sQQQQIIII",
            0x19,  # LC_SEGMENT_64
            72,
            b"__PAGEZERO\x00\x00\x00\x00\x00\x00\x00",
            0, 0, 0, 0,  # vmaddr, vmsize, fileoff, filesize
            0, 0, 0, 0,  # maxprot, initprot, nsects, flags
        )
    else:
        seg_cmd = struct.pack(
            "<II16sIIIIIII",
            0x1,  # LC_SEGMENT
            56,
            b"__PAGEZERO\x00\x00\x00\x00\x00\x00\x00",
            0, 0, 0, 0,  # vmaddr, vmsize, fileoff, filesize
            0, 0, 0, 0,  # maxprot, initprot, nsects, flags
        )

    # LC_BUILD_VERSION command
    minos = (major << 16) | (minor << 8) | patch
    build_version = struct.pack(
        "<IIIIII",
        LC_BUILD_VERSION,
        24,  # cmdsize
        1,   # platform: macOS
        minos,
        0,   # sdk
        0,   # ntools
    )

    return header + seg_cmd + build_version


# ---------------------------------------------------------------------------
# Mach-O parsing
# ---------------------------------------------------------------------------


def test_read_macho_detects_a_thin_x86_64_binary(tmp_path):
    binary = tmp_path / "thin-x86_64"
    binary.write_bytes(_thin_macho(CPU_TYPE_X86_64))

    info = macho.read_macho(binary)

    assert info is not None
    assert info.arches == {"x86_64"}
    assert not info.fat
    assert not info.is_universal


def test_read_macho_detects_a_thin_arm64_binary(tmp_path):
    binary = tmp_path / "thin-arm64"
    binary.write_bytes(_thin_macho(CPU_TYPE_ARM64))

    info = macho.read_macho(binary)

    assert info is not None
    assert info.arches == {"arm64"}


def test_read_macho_detects_a_universal_binary(tmp_path):
    binary = tmp_path / "universal"
    binary.write_bytes(
        _fat_macho([(CPU_TYPE_X86_64, b"x86"), (CPU_TYPE_ARM64, b"arm")])
    )

    info = macho.read_macho(binary)

    assert info is not None
    assert info.fat
    assert info.arches == {"x86_64", "arm64"}
    assert info.is_universal


def test_read_macho_ignores_non_macho_files(tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("this is not a binary")

    assert macho.read_macho(other) is None
    assert not macho.is_macho(other)


def test_read_macho_handles_a_missing_file(tmp_path):
    assert macho.read_macho(tmp_path / "absent") is None


def test_describe_arches(tmp_path):
    binary = tmp_path / "thin"
    binary.write_bytes(_thin_macho(CPU_TYPE_ARM64))

    assert "arm64" in macho.describe_arches(binary)
    assert macho.describe_arches(tmp_path / "absent") == "not Mach-O"


# ---------------------------------------------------------------------------
# universal2 merge
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_lipo(tmp_path, monkeypatch):
    """Provide a stand-in for lipo that concatenates the two inputs."""

    implementation = tmp_path / "lipo_impl.py"
    implementation.write_text(
        "import sys\n"
        "args = sys.argv[1:]\n"
        "output = args[args.index('-output') + 1]\n"
        "inputs = [arg for arg in args[1:args.index('-output')] if arg != '-create']\n"
        "data = b''\n"
        "for path in inputs:\n"
        "    data += open(path, 'rb').read()\n"
        "open(output, 'wb').write(data)\n"
    )

    if sys.platform == "win32":
        command = tmp_path / "lipo.bat"
        command.write_text(
            f'@"{sys.executable}" "{implementation}" %*\n'
        )
    else:
        command = tmp_path / "lipo"
        command.write_text(
            f'#!{sys.executable}\n'
            f'import runpy, sys\n'
            f'sys.argv[0] = "{implementation}"\n'
            f'runpy.run_path("{implementation}", run_name="__main__")\n'
        )
    command.chmod(0o755)

    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return command


def _make_app(app: Path, arch_cputype: int, extra: dict[str, bytes] | None = None):
    """Create a small fake application bundle for one architecture."""

    frameworks = app / "Contents" / "Frameworks"
    resources = app / "Contents" / "Resources"
    frameworks.mkdir(parents=True)
    resources.mkdir(parents=True)

    (frameworks / "libpython3.12.dylib").write_bytes(_thin_macho(arch_cputype))
    (frameworks / "module.so").write_bytes(_thin_macho(arch_cputype))
    (resources / "data.txt").write_text("architecture neutral")
    (resources / "legal").mkdir()
    (resources / "legal" / "LICENSE").write_text("licence")
    for relative, payload in (extra or {}).items():
        target = frameworks / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(payload)


def test_merge_universal2_combines_both_architectures(tmp_path, fake_lipo):
    intel = tmp_path / "intel" / "PDF Studio.app"
    arm64 = tmp_path / "arm64" / "PDF Studio.app"
    _make_app(intel, CPU_TYPE_X86_64)
    _make_app(arm64, CPU_TYPE_ARM64)
    output = tmp_path / "universal2" / "PDF Studio.app"

    report = merge_universal2.merge_bundles(intel, arm64, output)

    assert report.ok, report.failures
    assert (output / "Contents" / "Resources" / "data.txt").read_text() == (
        "architecture neutral"
    )
    assert (output / "Contents" / "Resources" / "legal" / "LICENSE").is_file()
    assert (output / "Contents" / "Frameworks" / "libpython3.12.dylib").is_file()


def test_merge_universal2_reports_an_architecture_specific_library(
    tmp_path, fake_lipo
):
    intel = tmp_path / "intel" / "PDF Studio.app"
    arm64 = tmp_path / "arm64" / "PDF Studio.app"
    _make_app(intel, CPU_TYPE_X86_64)
    _make_app(arm64, CPU_TYPE_ARM64)
    # A native library that only exists for Intel cannot be represented in a
    # universal binary, so the merge has to fail loudly.
    (arm64 / "Contents" / "Frameworks" / "intel-only.so").write_bytes(
        _thin_macho(CPU_TYPE_X86_64)
    )
    output = tmp_path / "universal2" / "PDF Studio.app"

    report = merge_universal2.merge_bundles(intel, arm64, output)

    assert not report.ok
    assert any(
        name.endswith("intel-only.so") for name in report.arch_only
    ), report.arch_only


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="creating symlinks needs Developer Mode or elevated privileges",
)
def test_merge_universal2_preserves_symlinks(tmp_path, fake_lipo):
    intel = tmp_path / "intel" / "PDF Studio.app"
    arm64 = tmp_path / "arm64" / "PDF Studio.app"
    _make_app(intel, CPU_TYPE_X86_64)
    _make_app(arm64, CPU_TYPE_ARM64)
    for app in (intel, arm64):
        frameworks = app / "Contents" / "Frameworks"
        (frameworks / "libpython3.12.dylib").rename(
            frameworks / "libpython3.12.1.0.dylib"
        )
        os.symlink(
            "libpython3.12.1.0.dylib", frameworks / "libpython3.12.dylib"
        )
    output = tmp_path / "universal2" / "PDF Studio.app"

    report = merge_universal2.merge_bundles(intel, arm64, output)

    assert report.ok, report.failures
    link = output / "Contents" / "Frameworks" / "libpython3.12.dylib"
    assert link.is_symlink()
    assert os.readlink(link) == "libpython3.12.1.0.dylib"


# ---------------------------------------------------------------------------
# macOS deployment target
# ---------------------------------------------------------------------------


def test_deployment_target_reads_the_build_version_command(tmp_path):
    binary = tmp_path / "library.dylib"
    binary.write_bytes(_macho_with_build_version(CPU_TYPE_ARM64, 15, 0))

    assert macho.deployment_target(binary) == (15, 0, 0)


def test_deployment_target_ignores_a_file_without_one(tmp_path):
    binary = tmp_path / "library.dylib"
    binary.write_bytes(_thin_macho(CPU_TYPE_ARM64))

    assert macho.deployment_target(binary) is None


def test_deployment_target_ignores_a_file_that_is_not_macho(tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("this is not a binary")

    assert macho.deployment_target(other) is None


def _make_macos_app(root: Path, minimum: str, targets: list[tuple[int, int]]) -> Path:
    """Create a macOS app bundle with the given deployment targets.

    ``minimum`` is the LSMinimumSystemVersion written into Info.plist.
    ``targets`` are the (major, minor) deployment targets of the binaries
    that are placed inside the bundle.
    """

    import plistlib

    contents = root / "Contents"
    macos = contents / "MacOS"
    frameworks = contents / "Frameworks"
    macos.mkdir(parents=True)
    frameworks.mkdir(parents=True)

    with open(contents / "Info.plist", "wb") as handle:
        plistlib.dump(
            {
                "CFBundleIdentifier": "com.pdfstudio.app",
                "LSMinimumSystemVersion": minimum,
            },
            handle,
        )

    executable = macos / "pdfstudio"
    executable.write_bytes(_macho_with_build_version(CPU_TYPE_ARM64, *targets[0]))
    executable.chmod(0o755)

    for index, target in enumerate(targets[1:]):
        (frameworks / f"lib{index}.dylib").write_bytes(
            _macho_with_build_version(CPU_TYPE_ARM64, *target)
        )

    return root


def test_deployment_target_check_accepts_a_consistent_bundle(tmp_path):
    """Every binary must be no newer than the version Info.plist claims."""

    app = _make_macos_app(tmp_path / "PDF Studio.app", "13.0", [(11, 0), (13, 0)])

    check = verify_bundle._compute_macos_deployment_target(app, macho)

    assert check.passed
    assert "13.0" in check.detail
    assert "13.0" in check.detail


def test_deployment_target_check_rejects_a_bundle_that_is_too_new(tmp_path):
    """A library built for a newer macOS breaks the promise in Info.plist.

    This is the bug that made the published installers fail to start on
    Catalina through Sonoma: the bundle said 11.0 but shipped a library
    that needed macOS 15.
    """

    app = _make_macos_app(tmp_path / "PDF Studio.app", "11.0", [(11, 0), (15, 0)])

    check = verify_bundle._compute_macos_deployment_target(app, macho)

    assert not check.passed
    assert "15.0" in check.detail


def test_deployment_target_check_accepts_an_exact_match(tmp_path):
    app = _make_macos_app(tmp_path / "PDF Studio.app", "10.15", [(10, 15)])

    check = verify_bundle._compute_macos_deployment_target(app, macho)

    assert check.passed


def test_deployment_target_check_accepts_a_bundle_without_binaries(tmp_path):
    """A bundle with nothing to inspect must not fail the build."""

    app = tmp_path / "PDF Studio.app"
    (app / "Contents").mkdir(parents=True)

    check = verify_bundle._compute_macos_deployment_target(app, macho)

    assert check.passed
    assert "no Mach-O files" in check.detail


def test_deployment_target_check_reads_the_declared_minimum(tmp_path):
    """The declared minimum comes from Info.plist, not from a constant."""

    app = _make_macos_app(tmp_path / "PDF Studio.app", "13.0", [(13, 0)])

    check = verify_bundle._compute_macos_deployment_target(app, macho)

    assert check.passed
    assert "declared 13.0" in check.detail


# ---------------------------------------------------------------------------
# Bundle verification
# ---------------------------------------------------------------------------


def _make_minimal_bundle(root: Path) -> Path:
    """Create a bundle that satisfies every required check."""

    internal = root / "_internal"
    internal.mkdir(parents=True)

    (root / "pdfstudio").write_bytes(_thin_macho(CPU_TYPE_X86_64))
    (root / "pdfstudio").chmod(0o755)

    (internal / "libpython3.12.so.1.0").write_bytes(b"python")
    dynload = internal / "python3.12" / "lib-dynload"
    dynload.mkdir(parents=True)
    (dynload / "_json.cpython-312-x86_64-linux-gnu.so").write_bytes(b"module")

    pyside = internal / "PySide6"
    pyside.mkdir()
    (pyside / "QtCore.abi3.so").write_bytes(b"pyside")

    qt = pyside / "Qt" / "lib"
    qt.mkdir(parents=True)
    (qt / "libQt6Core.so.6").write_bytes(b"qt")

    plugins = pyside / "Qt" / "plugins" / "platforms"
    plugins.mkdir(parents=True)
    (plugins / "libqxcb.so").write_bytes(b"plugin")

    fitz = internal / "fitz"
    fitz.mkdir()
    (fitz / "__init__.py").write_text("")

    onnx = internal / "onnxruntime"
    onnx.mkdir()
    (onnx / "__init__.py").write_text("")

    models = internal / "rapidocr_onnxruntime" / "models"
    models.mkdir(parents=True)
    (models / "ch_PP-OCRv4_det_infer.onnx").write_bytes(b"model")

    pil = internal / "PIL"
    pil.mkdir()
    (pil / "__init__.py").write_text("")

    for package in ("docx", "openpyxl", "pptx"):
        directory = internal / package
        directory.mkdir()
        (directory / "__init__.py").write_text("")

    legal = internal / "pdf_studio" / "legal"
    legal.mkdir(parents=True)
    (legal / "LICENSE").write_text("licence")
    (legal / "NOTICE").write_text("notice")
    (legal / "THIRD_PARTY_NOTICES").write_text("notices")

    tesseract = internal / "pdf_studio" / "tesseract"
    (tesseract / "bin").mkdir(parents=True)
    (tesseract / "bin" / "tesseract").write_bytes(b"tesseract")
    (tesseract / "bin" / "tesseract").chmod(0o755)
    (tesseract / "share" / "tessdata").mkdir(parents=True)
    (tesseract / "share" / "tessdata" / "eng.traineddata").write_bytes(b"data")

    return root


def test_verify_bundle_accepts_a_complete_bundle(tmp_path):
    bundle = _make_minimal_bundle(tmp_path / "bundle")

    checks, executable = verify_bundle.verify(bundle)

    failures = [check for check in checks if not check.passed]
    assert not failures, [check.detail for check in failures]
    assert executable is not None


def test_verify_bundle_detects_a_missing_ocr_runtime(tmp_path):
    bundle = _make_minimal_bundle(tmp_path / "bundle")
    for model in (bundle / "_internal" / "rapidocr_onnxruntime" / "models").iterdir():
        model.unlink()

    checks, _ = verify_bundle.verify(bundle)

    names = {check.name: check.passed for check in checks}
    assert names["RapidOCR models"] is False


def test_verify_bundle_treats_tesseract_as_optional_by_default(tmp_path):
    """A developer bundle may leave the OCR runtime out."""

    bundle = _make_minimal_bundle(tmp_path / "bundle")
    shutil.rmtree(bundle / "_internal" / "pdf_studio" / "tesseract")

    checks, _ = verify_bundle.verify(bundle)

    names = {check.name: check.passed for check in checks}
    assert names["Tesseract executable"] is True
    assert names["Tesseract language data"] is True


def test_verify_bundle_can_require_the_tesseract_runtime(tmp_path):
    """A released installer has to carry the OCR runtime."""

    bundle = _make_minimal_bundle(tmp_path / "bundle")
    shutil.rmtree(bundle / "_internal" / "pdf_studio" / "tesseract")

    checks, _ = verify_bundle.verify(bundle, require_tesseract=True)

    names = {check.name: check.passed for check in checks}
    assert names["Tesseract executable"] is False
    assert names["Tesseract language data"] is False


def test_verify_bundle_accepts_a_bundle_with_the_tesseract_runtime(tmp_path):
    bundle = _make_minimal_bundle(tmp_path / "bundle")

    checks, _ = verify_bundle.verify(bundle, require_tesseract=True)

    failures = [check for check in checks if not check.passed]
    assert not failures, [check.detail for check in failures]


def test_verify_bundle_detects_a_missing_legal_document(tmp_path):
    bundle = _make_minimal_bundle(tmp_path / "bundle")
    (bundle / "_internal" / "pdf_studio" / "legal" / "LICENSE").unlink()

    checks, _ = verify_bundle.verify(bundle)

    legal = [check for check in checks if check.name == "Legal documents"]
    assert legal and legal[0].passed is False


def test_verify_bundle_detects_a_missing_source_offer(tmp_path):
    """AGPL-3.0 section 6 needs the NOTICE next to the licence."""

    bundle = _make_minimal_bundle(tmp_path / "bundle")
    (bundle / "_internal" / "pdf_studio" / "legal" / "NOTICE").unlink()

    checks, _ = verify_bundle.verify(bundle)

    legal = [check for check in checks if check.name == "Legal documents"]
    assert legal and legal[0].passed is False
    assert "NOTICE" in legal[0].detail


def test_verify_bundle_reports_a_missing_executable(tmp_path):
    bundle = _make_minimal_bundle(tmp_path / "bundle")
    (bundle / "pdfstudio").unlink()

    checks, executable = verify_bundle.verify(bundle)

    assert executable is None
    assert any(
        check.name == "Application executable" and not check.passed
        for check in checks
    )


def test_verify_bundle_cli_returns_zero_for_a_complete_bundle(tmp_path):
    bundle = _make_minimal_bundle(tmp_path / "bundle")

    result = subprocess.run(
        [sys.executable, str(PACKAGING / "verify_bundle.py"), str(bundle)],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "self-contained" in result.stdout


# ---------------------------------------------------------------------------
# The Linux bundle
# ---------------------------------------------------------------------------


def test_remove_duplicate_links_removes_a_link_to_another_directory(tmp_path):
    """A library may only have one path inside the bundle.

    ``$ORIGIN`` in a run path is the directory the loader opened the file
    from, so a library that is reachable under two names gets a run path
    that points at the wrong directories.
    """

    bundle = tmp_path / "bundle"
    (bundle / "_internal" / "wheel.libs").mkdir(parents=True)
    target = bundle / "_internal" / "wheel.libs" / "libthing.so.1"
    target.write_bytes(b"elf")
    link = bundle / "_internal" / "libthing.so.1"
    link.symlink_to(Path("wheel.libs") / "libthing.so.1")

    removed = bundle_system_libs.remove_duplicate_links(bundle)

    assert removed == ["_internal/libthing.so.1"]
    assert not link.exists()
    assert target.exists()


def test_remove_duplicate_links_keeps_a_link_next_to_its_target(tmp_path):
    """A link in the same directory names the same ``$ORIGIN``."""

    bundle = tmp_path / "bundle"
    (bundle / "_internal").mkdir(parents=True)
    target = bundle / "_internal" / "libthing.so.1.2.3"
    target.write_bytes(b"elf")
    link = bundle / "_internal" / "libthing.so.1"
    link.symlink_to(Path("libthing.so.1.2.3"))

    removed = bundle_system_libs.remove_duplicate_links(bundle)

    assert removed == []
    assert link.is_symlink()


def test_remove_duplicate_links_keeps_a_link_that_points_outside(tmp_path):
    """A link to a file outside the bundle is not ours to remove."""

    bundle = tmp_path / "bundle"
    (bundle / "_internal").mkdir(parents=True)
    outside = tmp_path / "libthing.so.1"
    outside.write_bytes(b"elf")
    link = bundle / "_internal" / "libthing.so.1"
    link.symlink_to(outside)

    removed = bundle_system_libs.remove_duplicate_links(bundle)

    assert removed == []
    assert link.is_symlink()


def test_search_directories_expands_origin(tmp_path):
    """``$ORIGIN`` stands for the directory the file was opened from."""

    library = tmp_path / "_internal" / "lib" / "libthing.so"
    directories = elfdeps.search_directories(
        library, ["$ORIGIN", "$ORIGIN/../syslibs", "/usr/lib"]
    )

    assert directories[0] == tmp_path / "_internal" / "lib"
    assert directories[1] == tmp_path / "_internal" / "syslibs"
    assert directories[2] == Path("/usr/lib")


def test_relative_runpath_entries_are_reported():
    """A run path entry that is relative to the working directory is unusable."""

    entries = ["$ORIGIN", "$ORIGIN/lib", "/usr/lib", "../elsewhere"]

    assert elfdeps.relative_runpath_entries(entries) == ["../elsewhere"]


def _system_library(name: str) -> Path | None:
    """The path of a system library, as the dynamic linker would find it."""

    try:
        output = subprocess.run(
            ["ldconfig", "-p"], capture_output=True, text=True, check=False
        ).stdout
    except OSError:
        return None
    for line in output.splitlines():
        if "=>" not in line:
            continue
        left, right = line.split("=>", 1)
        if left.strip().split()[0] != name:
            continue
        path = right.strip().split(" (")[0]
        if "i386" in path or "i686" in path or "32" in Path(path).parent.parts:
            # The 32 bit library is not the one we are looking for.
            continue
        return Path(path)
    return None


def _copy_with_dependencies(source: Path, target: Path, seen: set[str]) -> None:
    """Copy a library and everything it needs into the bundle."""

    if source.name in seen:
        return
    seen.add(source.name)
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source.resolve(), target / source.name)
    for needed in elfdeps.read_needed(source.resolve()):
        if needed in elfdeps.GLIBC_CORE:
            continue
        dependency = _system_library(needed)
        if dependency is not None:
            _copy_with_dependencies(dependency, target, seen)


def test_missing_dependencies_reports_a_library_outside_the_bundle(tmp_path):
    """The check only accepts a library that is really inside the bundle."""

    source = Path("/lib/x86_64-linux-gnu/libxcb.so.1")
    if not source.is_file():
        pytest.skip("libxcb is not available on this machine")

    bundle = tmp_path / "bundle"
    (bundle / "_internal" / "syslibs").mkdir(parents=True)
    library = bundle / "_internal" / "syslibs" / "libxcb.so.1"
    library.write_bytes(source.read_bytes())

    runpaths = {
        path: ["$ORIGIN", "$ORIGIN/../syslibs"]
        for path in elfdeps.elf_files(bundle)
    }
    missing = elfdeps.missing_dependencies(bundle, runpaths=runpaths)

    # libxcb needs libXau, which is not in the bundle.
    assert any(soname == "libXau.so.6" for _, soname in missing)


def test_missing_dependencies_accepts_a_library_inside_the_bundle(tmp_path):
    """A library that is in the bundle is not reported."""

    source = Path("/lib/x86_64-linux-gnu/libxcb.so.1")
    if not source.is_file():
        pytest.skip("libxcb is not available on this machine")

    bundle = tmp_path / "bundle"
    library_dir = bundle / "_internal" / "syslibs"
    library_dir.mkdir(parents=True)
    _copy_with_dependencies(source, library_dir, set())

    runpaths = {
        path: ["$ORIGIN", "$ORIGIN/../syslibs"]
        for path in elfdeps.elf_files(bundle)
    }
    missing = elfdeps.missing_dependencies(bundle, runpaths=runpaths)

    assert [soname for _, soname in missing] == []


# Checksums and release notes
# ---------------------------------------------------------------------------


def test_write_checksums_lists_every_installer(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "pdfstudio.deb").write_bytes(b"deb")
    (dist / "pdfstudio_0.1.0_amd64.deb").write_bytes(b"deb")
    (dist / "pdfstudio.msi").write_bytes(b"msi")
    (dist / "pdfstudio_0.1.0_x64.dmg").write_bytes(b"dmg")
    (dist / "pdfstudio_0.1.0_arm64.pkg").write_bytes(b"pkg")
    # The one-folder build output is not an installer and must be left out.
    (dist / "pdfstudio").mkdir()

    assert write_checksums.main(["--dist", str(dist)]) == 0

    lines = (dist / "SHA256SUMS").read_text().strip().splitlines()
    names = [line.split("  ", 1)[1] for line in lines]
    assert names == [
        "pdfstudio.deb",
        "pdfstudio_0.1.0_amd64.deb",
        "pdfstudio.msi",
        "pdfstudio_0.1.0_x64.dmg",
        "pdfstudio_0.1.0_arm64.pkg",
    ]
    for line in lines:
        digest, name = line.split("  ", 1)
        assert len(digest) == 64
        assert digest == write_checksums.sha256(dist / name)


def test_write_checksums_fails_without_installers(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()

    assert write_checksums.main(["--dist", str(dist)]) == 1
    assert not (dist / "SHA256SUMS").exists()


def test_release_notes_only_list_present_installers(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "pdfstudio_0.1.0_amd64.deb").write_bytes(b"deb")

    notes = write_release_notes.build_release_notes(dist, "0.1.0")

    assert "Linux (Ubuntu/Debian x86_64)" in notes
    assert "pdfstudio_0.1.0_amd64.deb" in notes
    # The macOS installers are not in this folder, so they must not be
    # advertised as if they were downloadable.
    assert "macOS (Apple Silicon, arm64)" not in notes


def test_release_notes_describe_every_platform(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in (
        "pdfstudio_0.1.0_amd64.deb",
        "pdfstudio_0.1.0_x64.msi",
        "pdfstudio_0.1.0_x64.dmg",
        "pdfstudio_0.1.0_x64.pkg",
        "pdfstudio_0.1.0_arm64.dmg",
        "pdfstudio_0.1.0_arm64.pkg",
        "pdfstudio_0.1.0_universal2.dmg",
        "pdfstudio_0.1.0_universal2.pkg",
    ):
        (dist / name).write_bytes(b"payload")

    notes = write_release_notes.build_release_notes(dist, "0.1.0")

    for expected in (
        "Linux (Ubuntu/Debian x86_64)",
        "Windows (x64)",
        "macOS (Apple Silicon, arm64)",
        "macOS (Intel, x86_64)",
        "macOS (universal2",
    ):
        assert expected in notes


def test_release_notes_name_only_the_published_macos_architectures(tmp_path):
    """The requirements block must not advertise a download that is absent.

    A release that carries only the Intel installer must not say that
    Apple Silicon is supported: a reader would look for an arm64 download
    that is not there.
    """
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "pdfstudio_0.1.0_x64.dmg").write_bytes(b"dmg")
    (dist / "pdfstudio_0.1.0_x64.pkg").write_bytes(b"pkg")

    notes = write_release_notes.build_release_notes(dist, "0.1.0")

    assert "10.15 (Catalina) or newer on Intel" in notes
    assert "No Apple Silicon installer is published in this release." in notes
    assert "on Apple Silicon" not in notes


def test_release_notes_name_both_macos_architectures_when_both_are_published(
    tmp_path,
):
    """Both architectures are named when both installers are published."""
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in (
        "pdfstudio_0.1.0_x64.dmg",
        "pdfstudio_0.1.0_x64.pkg",
        "pdfstudio_0.1.0_arm64.dmg",
        "pdfstudio_0.1.0_arm64.pkg",
    ):
        (dist / name).write_bytes(b"payload")

    notes = write_release_notes.build_release_notes(dist, "0.1.0")

    assert "11.0 (Big Sur) or newer on Apple Silicon" in notes
    assert "10.15 (Catalina) or newer on Intel" in notes
    assert "installer is published in this release" not in notes


def test_release_notes_state_that_nothing_must_be_installed(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "pdfstudio_0.1.0_amd64.deb").write_bytes(b"deb")

    notes = write_release_notes.build_release_notes(dist, "0.1.0")

    assert "does not have to install" in notes
    assert "Python, Tesseract" in notes


def test_release_notes_use_the_version_of_the_release(tmp_path):
    # The file names carry the version, so a release with a different
    # version has to describe its own files and not the ones of an older
    # release.
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "pdfstudio_0.2.0_amd64.deb").write_bytes(b"deb")
    (dist / "pdfstudio_0.2.0_arm64.dmg").write_bytes(b"dmg")

    notes = write_release_notes.build_release_notes(dist, "0.2.0")

    assert "pdfstudio_0.2.0_amd64.deb" in notes
    assert "pdfstudio_0.2.0_arm64.dmg" in notes
    assert "pdfstudio_0.1.0" not in notes


def test_release_notes_name_the_tag_the_build_came_from(tmp_path, monkeypatch):
    # A workflow that is started by hand for an existing tag checks out a
    # branch, so the tag has to be passed in explicitly. Otherwise the notes
    # would name the branch instead of the release.
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "pdfstudio_0.1.0_amd64.deb").write_bytes(b"deb")

    monkeypatch.setenv("PDFSTUDIO_RELEASE_TAG", "v0.1.0")
    monkeypatch.setenv("GITHUB_REF_NAME", "main")

    notes = write_release_notes.build_release_notes(dist, "0.1.0")

    assert "built from tag v0.1.0" in notes


# ---------------------------------------------------------------------------
# The macOS build script
# ---------------------------------------------------------------------------

BUILD_SCRIPT = PACKAGING / "macos" / "build_macos.sh"


def _fake_repository(tmp_path: Path) -> Path:
    """Copy the packaging tree into an isolated directory.

    The build script derives its project root from its own location and
    creates a virtual environment there. Running it against the real
    repository would rewrite the developer's virtual environment, so the
    script is exercised against a copy instead.
    """

    import shutil

    root = tmp_path / "repo"
    (root / "packaging").mkdir(parents=True)
    shutil.copytree(PACKAGING, root / "packaging" / "packaging", dirs_exist_ok=True)
    shutil.copytree(
        PACKAGING / "macos", root / "packaging" / "macos", dirs_exist_ok=True
    )
    return root


def _fake_macos_tools(tmp_path: Path, host_arch: str = "arm64") -> Path:
    """Create a directory of stand-ins for the macOS command-line tools."""

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()

    uname = bin_dir / "uname"
    uname.write_text(
        "#!/usr/bin/env bash\n"
        'case "$1" in\n'
        '  -s) echo "Darwin" ;;\n'
        f'  -m) echo "{host_arch}" ;;\n'
        '  *) echo "Darwin" ;;\n'
        "esac\n"
    )
    uname.chmod(0o755)

    for name in ("codesign", "hdiutil", "pkgbuild", "productbuild", "arch"):
        tool = bin_dir / name
        tool.write_text("#!/usr/bin/env bash\nexit 0\n")
        tool.chmod(0o755)

    return bin_dir


def _fake_python(bin_dir: Path, reports_arch: str) -> Path:
    """Create a stand-in Python that reports one fixed architecture.

    It answers only the queries the build script makes before it starts
    a real build: the architecture of the interpreter, the application
    version, the Python version (for the floor check), and the floor's
    minimum Python version for an architecture.
    """

    python = bin_dir / "python3"
    python.write_text(
        "#!/usr/bin/env bash\n"
        "args=\"$*\"\n"
        'case "$args" in\n'
        "  *platform.machine*)\n"
        f'    echo "{reports_arch}"; exit 0 ;;\n'
        "  *__version__*)\n"
        '    echo "0.1.0"; exit 0 ;;\n'
        "  *sys.version_info[:2]*|*sys.version_info*)\n"
        '    echo "3.11"; exit 0 ;;\n'
        "  *--python-version*)\n"
        '    echo "3.11"; exit 0 ;;\n'
        "esac\n"
        "if [[ \"$args\" == *\"-m venv\"* ]]; then\n"
        "  target=\"${args##*-m venv }\"\n"
        "  mkdir -p \"$target/bin\"\n"
        "  cp \"$0\" \"$target/bin/python\"\n"
        "  chmod 755 \"$target/bin/python\"\n"
        "fi\n"
        "exit 0\n"
    )
    python.chmod(0o755)
    return python


def _run_build_script(
    tmp_path: Path,
    *arguments: str,
    host_arch: str = "arm64",
    python_arch: str | None = None,
):
    """Run the macOS build script with the macOS tools stubbed out.

    The script runs against an isolated copy of the repository so that it
    cannot touch the real virtual environment.
    """

    repo = _fake_repository(tmp_path)
    bin_dir = _fake_macos_tools(tmp_path, host_arch)
    environment = dict(os.environ)
    environment["PATH"] = f"{bin_dir}{os.pathsep}{environment['PATH']}"

    if python_arch is not None:
        fake = _fake_python(bin_dir, python_arch)
        environment["PDFSTUDIO_PYTHON"] = str(fake)

    return subprocess.run(
        ["bash", str(repo / "packaging" / "macos" / "build_macos.sh"), *arguments],
        capture_output=True,
        text=True,
        env=environment,
        cwd=str(repo),
        timeout=120,
    )


# The macOS build script is a POSIX shell script and is only exercised on
# the systems that can run it.
requires_posix_shell = pytest.mark.skipif(
    sys.platform == "win32",
    reason="the macOS build script needs a POSIX shell",
)


@requires_posix_shell
def test_build_script_rejects_an_unknown_architecture(tmp_path):
    result = _run_build_script(tmp_path, "--arch", "mips")

    assert result.returncode == 1
    assert "unknown architecture" in result.stderr


def test_build_script_reports_a_missing_python_for_an_impossible_architecture(
    tmp_path,
):
    # An Intel Mac cannot build an Apple Silicon bundle, and the script has
    # to say so instead of producing a broken installer.
    result = _run_build_script(
        tmp_path, "--arch", "arm64", host_arch="x86_64", python_arch="x86_64"
    )

    assert result.returncode == 1
    assert (
        "arm64 cannot be built on an Intel Mac" in result.stderr
        or "no Python" in result.stderr
    )


def test_build_script_explains_the_rosetta_requirement(tmp_path):
    # The host has an Apple Silicon interpreter but no Intel one, so the
    # script has to point at Rosetta and at the python.org installer.
    result = _run_build_script(
        tmp_path,
        "--arch",
        "x86_64",
        host_arch="arm64",
        python_arch="arm64",
    )

    assert result.returncode == 1
    assert "Rosetta" in result.stderr
    assert "python.org" in result.stderr


def test_build_script_parses_the_architecture_list(tmp_path):
    """Check the architecture list parser directly.

    The parser is extracted from the script so that it can be exercised
    without running a build.
    """

    source = BUILD_SCRIPT.read_text()
    start = source.index("build_arch_list() {")
    end = source.index("\n}\n", start) + len("\n}\n")
    function = source[start:end]

    script = tmp_path / "arch_list_test.sh"
    script.write_text(
        'HOST_ARCH="arm64"\n'
        "fail() { echo \"error: $*\" >&2; exit 1; }\n"
        f"{function}\n"
        'build_arch_list "host"\n'
        'build_arch_list "x86_64,arm64"\n'
        'build_arch_list "universal2"\n'
        'build_arch_list "arm64, x86_64"\n'
    )

    result = subprocess.run(
        ["bash", str(script)], capture_output=True, text=True, timeout=60
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == [
        "arm64",
        "x86_64",
        "arm64",
        "universal2",
        "arm64",
        "x86_64",
    ]


# ---------------------------------------------------------------------------
# The screenshot capture script
# ---------------------------------------------------------------------------

SCREENSHOT_SCRIPT = ROOT / "scripts" / "capture_screenshots.py"
SCREENSHOT_DIR = ROOT / "docs" / "screenshots"


def test_capture_script_imports_without_error():
    """The script must import cleanly; otherwise the CI screenshots job fails."""

    # Import the script as a module. It has one side effect: it points
    # PDF_STUDIO_HOME at a throw-away directory, so the previous value is
    # restored afterwards and the rest of the test run is unaffected.
    previous = os.environ.get("PDF_STUDIO_HOME")
    spec = importlib.util.spec_from_file_location("capture", SCREENSHOT_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    finally:
        if previous is None:
            os.environ.pop("PDF_STUDIO_HOME", None)
        else:
            os.environ["PDF_STUDIO_HOME"] = previous

    # The expected functions are present.
    assert hasattr(module, "main")
    assert hasattr(module, "build_window")
    assert hasattr(module, "grab")
    assert hasattr(module, "show_at_size")
    assert hasattr(module, "build_pair")


def test_capture_script_help_works():
    """``--help`` exits zero and prints the usage."""

    import subprocess

    result = subprocess.run(
        [sys.executable, str(SCREENSHOT_SCRIPT), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout.lower()


def test_repository_screenshots_exist_and_have_the_right_size():
    """Every picture referenced in the README must exist and have the
    expected dimensions.

    The CI job renders the pictures afresh and checks the same thing, so
    a broken or missing picture cannot reach the repository.
    """

    from PIL import Image

    expected = {
        "home-light.png": (1600, 1000),
        "home-dark.png": (1600, 1000),
        "document-light-welcome.png": (1600, 1000),
        "document-dark-welcome.png": (1600, 1000),
        "organize-light-welcome.png": (1600, 1000),
        "organize-dark-welcome.png": (1600, 1000),
        "form-light-project-form.png": (1600, 1000),
        "form-dark-project-form.png": (1600, 1000),
        "hero-home.png": (3292, 1056),
        "hero-document.png": (3292, 1056),
        "hero-organize.png": (3292, 1056),
        "hero-form.png": (3292, 1056),
    }

    for name, size in expected.items():
        path = SCREENSHOT_DIR / name
        assert path.is_file(), f"{name} is missing"
        with Image.open(path) as image:
            assert image.size == size, f"{name} is {image.size}, expected {size}"


# Runtime package resolver
# ---------------------------------------------------------------------------


def test_runtime_packages_parse_reads_the_groups():
    """The package list is a set of groups, one per line, alternatives
    separated by ``|``, optional groups marked with ``?``.
    """
    import tempfile
    from pathlib import Path

    content = (
        "liba\n"
        "libb|libb-alt\n"
        "?libc\n"
        "?libd|libd-alt\n"
        "# comment\n"
        "\n"
    )
    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        f.write(content)
        path = Path(f.name)
    try:
        groups = install_runtime_packages.parse_packages(path)
        assert groups == [
            ["liba"],
            ["libb", "libb-alt"],
            ["?libc"],
            ["?libd", "libd-alt"],
        ]
    finally:
        path.unlink()


def test_runtime_packages_parse_rejects_empty_lines():
    """A line without a package name is an error."""
    import tempfile
    from pathlib import Path

    with tempfile.NamedTemporaryFile("w", delete=False) as f:
        f.write("liba\n|\nlibb\n")
        path = Path(f.name)
    try:
        with pytest.raises(ValueError, match="the line has no package name"):
            install_runtime_packages.parse_packages(path)
    finally:
        path.unlink()


def test_runtime_packages_resolve_picks_first_available(monkeypatch):
    """resolve() picks the first available package from each group."""
    available = {"libb", "libd"}

    def fake_available(name):
        return name in available

    monkeypatch.setattr(install_runtime_packages, "available", fake_available)

    groups = [["liba"], ["libb", "libb-alt"], ["?libc"], ["?libd", "libd-alt"]]
    chosen, missing = install_runtime_packages.resolve(groups)

    assert chosen == ["libb", "libd"]
    assert missing == [["liba"]]


def test_runtime_packages_resolve_optional_groups_never_missing(monkeypatch):
    """Optional groups are never an error when nothing is available."""
    def fake_available(name):
        return False

    monkeypatch.setattr(install_runtime_packages, "available", fake_available)

    groups = [["?libc", "?libc-alt"]]
    chosen, missing = install_runtime_packages.resolve(groups)

    assert chosen == []
    assert missing == []


def test_runtime_packages_available_uses_policy_not_show(monkeypatch):
    """available() uses apt-cache policy, not apt-cache show.

    In the Ubuntu 24.04 t64 transition the old names survive as transitional
    packages with no version of their own. apt-cache show succeeds and prints
    nothing for them, while apt-cache policy reports Candidate: (none), and
    the latter is the question that actually determines installability.
    """
    import subprocess

    # A transitional package: apt-cache show succeeds (rc=0) but prints
    # nothing, while apt-cache policy reports Candidate: (none).
    def fake_run_show(args, **kwargs):
        if args[:2] == ["apt-cache", "show"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:2] == ["apt-cache", "policy"]:
            return subprocess.CompletedProcess(
                args, 0,
                "libtrans:\n  Installed: (none)\n  Candidate: (none)\n  Version table:\n",
                "",
            )
        return subprocess.CompletedProcess(args, 0, "", "")

    def fake_run_policy(args, **kwargs):
        if args[:2] == ["apt-cache", "show"]:
            return subprocess.CompletedProcess(args, 0, "", "")
        if args[:2] == ["apt-cache", "policy"]:
            return subprocess.CompletedProcess(
                args, 0,
                "libtrans:\n  Installed: (none)\n  Candidate: 1.0\n  Version table:\n",
                "",
            )
        return subprocess.CompletedProcess(args, 0, "", "")

    # Transitional: show succeeds but empty stdout; policy says (none).
    # The old available() would return True; the new one returns False.
    monkeypatch.setattr(subprocess, "run", fake_run_show)
    assert install_runtime_packages.available("libtrans") is False

    # Installable: policy says a version exists.
    monkeypatch.setattr(subprocess, "run", fake_run_policy)
    assert install_runtime_packages.available("libtrans") is True


def test_runtime_packages_list_contains_required_groups():
    """The runtime-packages.txt file has the right structure and includes
    the t64 alternatives for the packages that changed names.
    """
    path = PACKAGING / "ci" / "runtime-packages.txt"
    content = path.read_text()
    groups = install_runtime_packages.parse_packages(path)

    # Every group must have at least one name.
    assert all(len(g) >= 1 for g in groups)

    # The six packages that gained t64 names in noble must list both.
    t64_pairs = {
        "libatk1.0-0": "libatk1.0-0t64",
        "libatk-bridge2.0-0": "libatk-bridge2.0-0t64",
        "libatspi2.0-0": "libatspi2.0-0t64",
        "libcups2": "libcups2t64",
        "libglib2.0-0": "libglib2.0-0t64",
        "libgnutls30": "libgnutls30t64",
        "libgtk-3-0": "libgtk-3-0t64",
        "libhogweed6": "libhogweed6t64",
        "libnettle8": "libnettle8t64",
        "libpng16-16": "libpng16-16t64",
        "libreadline8": "libreadline8t64",
        "libunistring2": "libunistring5",  # special case: different name
    }
    for old, new in t64_pairs.items():
        found = False
        for g in groups:
            names = [n.lstrip("?") for n in g]
            if old in names and new in names:
                # The old name should come first so 22.04 picks it.
                assert names.index(old) < names.index(new), (
                    f"{old} must be before {new} in the group {g}"
                )
                found = True
                break
        assert found, f"missing t64 pair {old} | {new} in {content}"

    # libsharpyuv0 is optional (only in noble).
    assert any(g == ["?libsharpyuv0"] for g in groups)


def test_runtime_packages_self_healing_update(monkeypatch, tmp_path):
    """A package list that cannot be resolved is refreshed and tried again.

    A cache that has never been updated makes every package look absent, so
    a resolution that fails for that reason is not a resolution that failed:
    the archive simply was not read yet.
    """
    packages = tmp_path / "packages.txt"
    packages.write_text("liba\nlibb|libb-alt\n")

    calls = {"available": 0, "update": 0, "install": 0}

    def fake_available(name):
        calls["available"] += 1
        # Before the update nothing is available; after it everything is.
        return calls["update"] > 0

    def fake_update():
        calls["update"] += 1
        return True

    def fake_install(packages):
        calls["install"] += 1
        return 0

    monkeypatch.setattr(install_runtime_packages, "available", fake_available)
    monkeypatch.setattr(install_runtime_packages, "update", fake_update)
    monkeypatch.setattr(install_runtime_packages, "install", fake_install)

    assert install_runtime_packages.main(["--packages-file", str(packages)]) == 0

    assert calls["update"] == 1
    assert calls["install"] == 1


def test_runtime_packages_no_update_skips_the_refresh(monkeypatch, tmp_path):
    """--no-update reports the missing names instead of refreshing."""
    packages = tmp_path / "packages.txt"
    packages.write_text("liba\n")

    calls = {"update": 0}

    monkeypatch.setattr(install_runtime_packages, "available", lambda name: False)

    def fake_update():
        calls["update"] += 1
        return True

    monkeypatch.setattr(install_runtime_packages, "update", fake_update)

    assert (
        install_runtime_packages.main(
            ["--packages-file", str(packages), "--no-update"]
        )
        == 1
    )
    assert calls["update"] == 0


# macOS build regression
# ---------------------------------------------------------------------------


def test_macos_dependency_floor_cli_prints_python_version():
    """dependency_floor.py --python-version prints the floor version for each
    architecture. The build script reads this to pick the right interpreter.
    """
    import subprocess

    for arch, expected in (("x86_64", "3.11"), ("arm64", "3.11")):
        result = subprocess.run(
            [sys.executable, str(PACKAGING / "macos" / "dependency_floor.py"),
             "--python-version", arch],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected, (
            f"{arch}: expected {expected}, got {result.stdout!r}"
        )


def test_macos_dependency_floor_read_base_dependencies_matches_pyproject():
    """read_base_dependencies() must return exactly pyproject.toml's
    dependencies. The build script and the floor check read the same list,
    so a typo here would silently install the wrong pinned versions.
    """
    dependency_floor = _load(
        "pdfstudio_test_dependency_floor",
        PACKAGING / "macos" / "dependency_floor.py",
    )

    base = dependency_floor.read_base_dependencies()

    import tomllib

    with open(ROOT / "pyproject.toml", "rb") as fh:
        expected = tomllib.load(fh)["project"]["dependencies"]

    assert base == expected


def test_macos_get_macos_requirements_runs_for_each_arch():
    """get_macos_requirements.py must run without an ImportError for each
    architecture. It imports dependency_floor from its own directory, so the
    import path must resolve regardless of the current working directory.
    """
    import subprocess

    for arch in ("x86_64", "arm64"):
        result = subprocess.run(
            [sys.executable, str(PACKAGING / "macos" / "get_macos_requirements.py"),
             arch],
            capture_output=True, text=True, timeout=30,
        )
        assert result.returncode == 0, (
            f"{arch}: {result.stderr}\n{result.stdout}"
        )
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        assert len(lines) > 0, f"{arch}: produced no requirements"


def test_macos_build_script_defines_python_version_for_arch():
    """build_macos.sh must define python_version_for_arch; otherwise find_python_for
    calls an undefined function and every macOS build fails immediately.
    """
    script = (PACKAGING / "macos" / "build_macos.sh").read_text()
    assert "python_version_for_arch()" in script, "function definition missing"
    assert "python_version_for_arch " in script or "python_version_for_arch()" in script


def test_macos_build_script_creates_build_directory_before_requirements():
    """build_macos.sh must mkdir $BUILD_ROOT before writing the requirements
    file, otherwise "No such file or directory" stops the build.
    """
    script = (PACKAGING / "macos" / "build_macos.sh").read_text()
    mkdir_line = 'mkdir -p "$BUILD_ROOT"'
    req_line = 'run_for "$arch" "$venv/bin/python" "$PACKAGING/macos/get_macos_requirements.py"'
    mkdir_index = script.index(mkdir_line)
    req_index = script.index(req_line)
    assert mkdir_index < req_index


def test_macos_workflow_jobs_use_python_3_11():
    """The macOS jobs must build with Python 3.11 because PySide6 6.4.3,
    the last release that still runs on macOS 10.15, requires Python <3.12.
    """
    import yaml

    workflow = yaml.safe_load(
        (ROOT / ".github" / "workflows" / "build-installers.yml").read_text()
    )
    for job_name in ("macos-arm64", "macos-x64", "macos-universal2"):
        job = workflow["jobs"][job_name]
        setup_python = None
        for step in job["steps"]:
            if step.get("uses") == "actions/setup-python@v5":
                setup_python = step["with"]["python-version"]
        assert setup_python == "3.11", (
            f"{job_name} uses Python {setup_python}, expected 3.11"
        )


# ---------------------------------------------------------------------------
# The Linux container and the macOS Tesseract runtime
# ---------------------------------------------------------------------------


def _workflow() -> dict:
    import yaml

    return yaml.safe_load(
        (ROOT / ".github" / "workflows" / "build-installers.yml").read_text()
    )


def _step_script(job: dict, name: str) -> str:
    """Return the shell script of the named step of a job."""

    for step in job["steps"]:
        if step.get("name") == name:
            return step.get("run", "")
    raise AssertionError(f"the job has no step named {name!r}")


def test_linux_deb_job_bootstraps_python_inside_the_container():
    """The Linux build runs inside an ubuntu:22.04 container, which ships no
    Python at all. The job must therefore install one itself: the first build
    attempt failed at "python3 packaging/ci/with_diagnostics.py" with nothing
    but "python3: command not found" to show for it.

    "actions/setup-python" cannot help either, because it installs the
    interpreter into the host tool cache, which the container cannot use.
    """
    job = _workflow()["jobs"]["linux-deb"]

    setup_python = [
        step for step in job["steps"]
        if str(step.get("uses", "")).startswith("actions/setup-python")
    ]
    assert setup_python == [], (
        "actions/setup-python installs into the host tool cache, which the "
        "container of this job cannot use"
    )

    bootstrap = _step_script(job, "Install the build Python")
    assert "packaging/ci/bootstrap_python.sh" in bootstrap

    # The bootstrap has to run before the first step that uses an
    # interpreter, otherwise the job fails with the same error as before.
    bootstrap_index = [
        index for index, step in enumerate(job["steps"])
        if step.get("name") == "Install the build Python"
    ][0]
    for index, step in enumerate(job["steps"]):
        script = step.get("run", "")
        if "python" not in script:
            continue
        assert index > bootstrap_index or step.get("name") == "Install the build Python", (
            f"the step {step.get('name')!r} uses Python before the bootstrap runs"
        )


def test_bootstrap_python_script_publishes_the_interpreter():
    """The bootstrap script has to install an interpreter the project accepts
    and publish it under both names, because the build steps use "python3"
    and "python" interchangeably.
    """
    script = (PACKAGING / "ci" / "bootstrap_python.sh").read_text()

    assert "deadsnakes/ppa" in script, "the deadsnakes PPA is not added"
    assert "python${PYTHON_VERSION}" in script, (
        "the interpreter version is not parameterised"
    )
    assert 'ln -sf "$INTERPRETER" /usr/local/bin/python' in script
    assert 'ln -sf "$INTERPRETER" /usr/local/bin/python3' in script
    assert "python3 -m venv" in script, (
        "the script does not check that a virtual environment can be created"
    )


def test_macos_jobs_build_a_static_tesseract_runtime():
    """The macOS bundle must not contain a library that was built for the
    macOS release of the runner.

    Homebrew builds its formulas for the current release, so the Homebrew
    Tesseract runtime of the published v0.1.0 bundle carried a libzstd that
    required macOS 15 and the installer refused to start on anything older.
    The runtime is therefore compiled from source, statically, with the
    deployment target of the bundle.
    """
    workflow = _workflow()
    for job_name in ("macos-arm64", "macos-x64"):
        script = _step_script(workflow["jobs"][job_name], "Build bundled Tesseract")
        assert "--static" in script, f"{job_name} does not build Tesseract statically"
        commands = [
            line.strip()
            for line in script.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        assert not any(
            line.startswith("brew ") or " brew " in line for line in commands
        ), f"{job_name} still builds the Tesseract runtime against Homebrew"


def test_tesseract_script_builds_its_compression_libraries_from_source():
    """macOS has no static zlib or libpng outside the SDK, and a Homebrew
    archive would be built for the current macOS release. Both libraries are
    therefore compiled from source into the private prefix.
    """
    script = (PACKAGING / "tesseract" / "build_tesseract.sh").read_text()

    assert "build_zlib()" in script
    assert "build_libpng()" in script
    assert "ensure_zlib" in script and "ensure_libpng" in script
    assert "libz.a" in script and "libpng16.a" in script
    # The build has to refuse a runtime that needs a newer system than the
    # bundle claims to support.
    assert "requires macOS $build_version" in script


def test_tesseract_script_disables_the_optional_dependencies():
    """Tesseract looks for libarchive and libcurl. Neither is part of the
    OCR runtime the installer ships, and macOS has no libarchive, so both
    are switched off for the static build.
    """
    script = (PACKAGING / "tesseract" / "build_tesseract.sh").read_text()
    assert "-DDISABLE_ARCHIVE=ON" in script
    assert "-DDISABLE_CURL=ON" in script


def test_tesseract_static_build_avoids_the_homebrew_openmp_runtime():
    """OpenMP would link the staged executable against the OpenMP runtime of
    the build machine. On macOS that runtime is a Homebrew library, and a
    Homebrew library is built for the current macOS release, so it would
    raise the minimum system version of the bundle just like the libzstd of
    the published v0.1.0 installer did.
    """
    script = (PACKAGING / "tesseract" / "build_tesseract.sh").read_text()
    assert "-DOPENMP_BUILD=OFF" in script, (
        "the static build can still pull in an external OpenMP runtime"
    )


def test_tesseract_static_build_only_asks_for_the_missing_build_tools():
    """The static macOS build needs a few build tools, and the runner image
    already has all of them.

    Asking the package manager for tools that are already installed turns a
    local build into a network build, and a build that fails because a
    download was slow is a build that fails for no reason at all. The
    package manager is therefore only asked for the tools that are really
    missing, and it is never asked for a library.
    """
    script = (PACKAGING / "tesseract" / "build_tesseract.sh").read_text()
    assert "missing_formulas+=(" in script, (
        "the build tools are installed unconditionally"
    )
    assert 'brew install "${missing_formulas[@]}"' in script
    # A library formula would link a Homebrew library into the bundle.
    for formula in ("leptonica", "libarchive", "libpng", "zlib", "libtiff"):
        assert f"brew install {formula}" not in script, (
            f"the static build installs the Homebrew formula {formula}"
        )


def test_tesseract_static_build_finds_the_gnu_libtool():
    """macOS ships a program called "libtool" that is not the GNU libtool.

    The autotools build runs "libtoolize", so the presence of the system
    program says nothing about the build. Homebrew installs the commands of
    its libtool under a "g" prefix on macOS and only offers the normal
    names in a directory that is not on the path, so that directory has to
    be added before the build starts.
    """
    script = (PACKAGING / "tesseract" / "build_tesseract.sh").read_text()
    assert "have libtoolize || missing_formulas+=(libtool)" in script, (
        "the build looks for the system libtool instead of the GNU one"
    )
    assert "libexec/gnubin" in script, (
        "the directory with the GNU libtool commands is not added to the path"
    )
    assert 'export PATH' in script


def test_tesseract_stage_check_inspects_every_macho_file():
    """The deployment target check has to walk the whole stage.

    Looking at the executable alone would miss a library that was copied
    into the stage by accident, and such a library travels into the bundle
    and breaks it on the systems the installer claims to support.
    """
    script = (PACKAGING / "tesseract" / "build_tesseract.sh").read_text()
    assert 'find "$OUTPUT_DIR" -type f -print0' in script, (
        "the stage check does not walk the stage directory"
    )
    assert 'otool -L "$stage_binary"' in script, (
        "the stage check does not inspect the dependencies of every file"
    )
    assert 'otool -l "$stage_binary"' in script, (
        "the stage check does not inspect the deployment target of every file"
    )


def test_tesseract_script_passes_the_compiler_flags_as_separate_words():
    """The flags of the Leptonica build have to reach the compiler as
    separate arguments.

    An array cannot be embedded in a string without either losing the
    individual flags or adding quote characters to them, and a quote
    character in a compiler flag is a syntax error. Only macOS runs into
    this, because only macOS adds the deployment target to the flags, so
    a Linux build never notices the mistake.
    """
    script = (PACKAGING / "tesseract" / "build_tesseract.sh").read_text()
    exports = [
        line.strip()
        for line in script.splitlines()
        if line.strip().startswith("export CPPFLAGS=")
        or line.strip().startswith("export LDFLAGS=")
    ]
    assert exports, "the Leptonica build does not export its compiler flags"

    program = "\n".join(
        [
            "PREFIX=/opt/prefix",
            "extra_cflags=(-mmacosx-version-min=10.15)",
            "extra_ldflags=(-mmacosx-version-min=10.15)",
            *exports,
            'printf "%s\\n" "$CPPFLAGS"',
            'printf "%s\\n" "$LDFLAGS"',
        ]
    )
    result = subprocess.run(
        ["bash", "-c", program],
        capture_output=True,
        text=True,
        check=True,
    )
    lines = result.stdout.splitlines()
    assert len(lines) == 2, lines
    for line in lines:
        assert '"' not in line, f"the compiler flags carry a quote: {line}"
        assert "-mmacosx-version-min=10.15" in line, (
            f"the deployment target is missing from the flags: {line}"
        )


def _shell_function(script_path: Path, name: str) -> str:
    """Cut a single shell function out of a build script.

    The build scripts are shell programs, so they cannot be imported. The
    function under test is extracted as text and run on its own, with the
    commands it calls replaced by stubs.
    """
    lines = script_path.read_text().splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.startswith(f"{name}() {{"):
            start = index
            break
    assert start is not None, f"{name} is not defined in {script_path}"
    for index in range(start + 1, len(lines)):
        if lines[index] == "}":
            return "\n".join(lines[start:index + 1])
    raise AssertionError(f"{name} in {script_path} has no closing brace")


def _run_libpng_build(
    tmp_path: Path,
    install_short_name: bool,
) -> tuple[int, str, Path]:
    """Run the extracted build_libpng function against a fake source tree.

    Args:
        tmp_path: pytest temporary directory.
        install_short_name: if True, pre-create libpng.a -> libpng16.a link
            (simulating libpng's own install rule). If False, leave the
            short name absent so the build must create it.

    Returns:
        (returncode, stderr, short_library_path)
    """
    script_path = PACKAGING / "tesseract" / "build_tesseract.sh"
    function = _shell_function(script_path, "build_libpng")

    prefix = tmp_path / "prefix"
    (prefix / "lib").mkdir(parents=True)
    (prefix / "include").mkdir(parents=True)
    archive = prefix / "lib" / "libpng16.a"
    archive.write_bytes(b"!<arch>\n")

    if install_short_name:
        (prefix / "lib" / "libpng.a").symlink_to("libpng16.a")

    build_root = tmp_path / "build"
    source_dir = build_root / "libpng-1.6.44"

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # The download and the compile are not what this test is about: the
    # tarball is replaced by a directory with a configure script that does
    # nothing, and the build itself is skipped.
    tar_stub = bin_dir / "tar"
    tar_stub.write_text(
        "#!/bin/sh\n"
        'mkdir -p "$FAKE_SOURCE_DIR"\n'
        'printf "#!/bin/sh\\nexit 0\\n" > "$FAKE_SOURCE_DIR/configure"\n'
        'chmod +x "$FAKE_SOURCE_DIR/configure"\n'
    )
    tar_stub.chmod(0o755)
    make_stub = bin_dir / "make"
    make_stub.write_text("#!/bin/sh\nexit 0\n")
    make_stub.chmod(0o755)

    program = "\n".join(
        [
            "set -euo pipefail",
            f'PREFIX="{prefix}"',
            f'BUILD_ROOT="{build_root}"',
            f'DOWNLOAD_DIR="{tmp_path / "downloads"}"',
            'LIBPNG_VERSION="1.6.44"',
            'LIBPNG_URL="https://example.com/libpng-1.6.44.tar.gz"',
            'MACOSX_DEPLOYMENT_TARGET="10.15"',
            'BUILD_JOBS="1"',
            "download() { :; }",
            "log() { :; }",
            'fail() { echo "fail: $*" >&2; exit 1; }',
            function,
            "build_libpng",
        ]
    )
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["FAKE_SOURCE_DIR"] = str(source_dir)

    result = subprocess.run(
        ["bash", "-c", program],
        capture_output=True,
        text=True,
        env=env,
    )
    short = prefix / "lib" / "libpng.a"
    return result.returncode, result.stderr, short


def test_tesseract_libpng_build_keeps_the_short_library_name(tmp_path):
    """The libpng build must not copy the archive onto its own short name.

    libpng installs a link called "libpng.a" that points at its own
    archive, because its install rule links every known file name to the
    one the library is really called. A copy of the archive onto that link
    is refused by the copy command, and the build stops with a message
    about the two files being identical.

    The macOS build compiles libpng from source and therefore hits this;
    the Linux build uses the archive of the system and never sees it.
    """
    returncode, stderr, short = _run_libpng_build(tmp_path, install_short_name=True)
    assert returncode == 0, stderr
    assert short.exists(), "the short library name is missing"
    archive = tmp_path / "prefix" / "lib" / "libpng16.a"
    assert short.resolve() == archive.resolve(), (
        "the short library name does not point at the archive"
    )


def test_tesseract_libpng_build_creates_the_short_library_name(tmp_path):
    """When libpng does not install the short name itself, the build has to
    provide it, because Leptonica asks for the library as "-lpng"."""
    returncode, stderr, short = _run_libpng_build(tmp_path, install_short_name=False)
    assert returncode == 0, stderr
    assert short.exists(), "the short library name is missing"
    archive = tmp_path / "prefix" / "lib" / "libpng16.a"
    assert short.resolve() == archive.resolve(), (
        "the short library name does not point at the archive"
    )


def _run_deployment_check(
    tmp_path: Path,
    linked_libraries: list[str],
    deployment_target: str,
) -> tuple[int, str, str]:
    """Run the extracted macOS deployment check against a fake stage.

    Args:
        tmp_path: pytest temporary directory.
        linked_libraries: what the stubbed "otool -L" reports.
        deployment_target: what the stubbed "otool -l" reports as the
            minimum macOS version of the staged file.

    Returns:
        (returncode, stdout+stderr, the path of the staged file)
    """
    script_path = PACKAGING / "tesseract" / "build_tesseract.sh"
    function = _shell_function(script_path, "check_macos_deployment_target")

    stage = tmp_path / "stage"
    (stage / "bin").mkdir(parents=True)
    staged = stage / "bin" / "tesseract"
    # A little-endian 64-bit Mach-O header. The check recognises the file by
    # its magic number before it hands it to otool.
    staged.write_bytes(b"\xcf\xfa\xed\xfe" + b"\0" * 64)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    otool_stub = bin_dir / "otool"
    otool_stub.write_text(
        "#!/bin/sh\n"
        'case "$1" in\n'
        "  -L)\n"
        '    echo "/usr/lib/libSystem.B.dylib (compatibility version 1.0.0)"\n'
        + "".join(
            f'    echo "{library} (compatibility version 1.0.0)"\n'
            for library in linked_libraries
        )
        + "    ;;\n"
        "  -l)\n"
        "    echo '  cmd LC_BUILD_VERSION'\n"
        '    echo "  minos $FAKE_MINOS sdk 15.0"\n'
        "    ;;\n"
        "esac\n"
    )
    otool_stub.chmod(0o755)

    program = "\n".join(
        [
            "set -euo pipefail",
            f'OUTPUT_DIR="{stage}"',
            'MACOSX_DEPLOYMENT_TARGET="10.15"',
            "log() { :; }",
            'fail() { echo "fail: $*" >&2; exit 1; }',
            function,
            "check_macos_deployment_target",
        ]
    )
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["FAKE_MINOS"] = deployment_target

    result = subprocess.run(
        ["bash", "-c", program],
        capture_output=True,
        text=True,
        env=env,
    )
    return result.returncode, result.stdout + result.stderr, str(staged)


def test_macos_deployment_check_reports_a_library_outside_the_system(tmp_path):
    """A staged file that links against a Homebrew library has to be caught.

    The published v0.1.0 bundle shipped a Homebrew libzstd, and the
    installer refused to start on anything older than macOS 15.
    """
    returncode, output, staged = _run_deployment_check(
        tmp_path,
        linked_libraries=["/opt/homebrew/opt/zstd/lib/libzstd.1.dylib"],
        deployment_target="10.15",
    )
    assert returncode != 0, output
    assert "must not depend on a library outside the operating system" in output
    assert staged in output


def test_macos_deployment_check_rejects_a_newer_deployment_target(tmp_path):
    """A staged file that was built for a newer macOS has to be caught."""
    returncode, output, _ = _run_deployment_check(
        tmp_path,
        linked_libraries=[],
        deployment_target="15.0",
    )
    assert returncode != 0, output
    assert "requires macOS 15.0" in output


def test_macos_deployment_check_accepts_the_claimed_floor(tmp_path):
    """A staged file that matches the floor has to pass the check."""
    returncode, output, _ = _run_deployment_check(
        tmp_path,
        linked_libraries=[],
        deployment_target="10.15",
    )
    assert returncode == 0, output
    assert "local" not in output, (
        "the check must not run at the top level of the script, where the "
        "shell refuses the local keyword"
    )


def test_macos_deployment_check_is_a_function():
    """The deployment check has to be a function.

    The check declares its variables with the "local" keyword, and the
    shell only accepts that keyword inside a function. The check used to
    be a block at the top level of the script, where the build stopped
    with "local: can only be used in a function".
    """
    script_path = PACKAGING / "tesseract" / "build_tesseract.sh"
    function = _shell_function(script_path, "check_macos_deployment_target")
    assert "local " in function

    # The call has to be there as well, and it has to be guarded so that
    # the check only runs where its tools exist.
    text = script_path.read_text()
    assert "check_macos_deployment_target" in text
    assert text.count("check_macos_deployment_target") >= 2


def test_release_does_not_wait_for_the_macos_builds():
    """The release must not depend on the macOS builds.

    A job that *fails* is harmless as a dependency, because
    "continue-on-error" makes it count as satisfied. A job that is
    *cancelled* is not: GitHub skips the dependents of a cancelled job.
    The Apple Silicon runners are so scarce that the arm64 job is
    regularly cancelled while it waits for one, and the release was
    never published because of it.
    """
    jobs = _workflow()["jobs"]
    release = jobs["release"]

    needs = release.get("needs") or []
    assert isinstance(needs, list), "the needs of the release job must be a list"
    for macos_job in ("macos-arm64", "macos-x64", "macos-universal2"):
        assert macos_job not in needs, (
            f"the release job must not wait for {macos_job}: a cancelled "
            "macOS job would skip the release"
        )

    # The jobs that produce the Linux and Windows downloads are still hard
    # requirements.
    for required in ("test", "linux-deb", "windows-msi"):
        assert required in needs, f"the release job must wait for {required}"


def test_the_macos_installers_are_published_by_a_separate_job():
    """The macOS installers are attached to the release by a job of their
    own, which runs whenever the release exists.

    The job has to survive a macOS build that never ran, so its downloads
    of the macOS artifacts may not fail the job.
    """
    jobs = _workflow()["jobs"]
    assert "publish-macos" in jobs, (
        "the macOS installers need a job of their own, otherwise they are "
        "never attached to the release"
    )
    job = jobs["publish-macos"]

    # It has to run even when the macOS builds were cancelled.
    condition = job.get("if", "")
    assert "always()" in condition, (
        "the job must run even when the macOS builds were cancelled"
    )
    assert "needs.release.result == 'success'" in condition, (
        "the job must only run once the release itself exists"
    )

    needs = job.get("needs") or []
    for macos_job in ("macos-arm64", "macos-x64"):
        assert macos_job in needs, (
            f"publish-macos must know about {macos_job} so that it can "
            "wait for the build"
        )

    # A download of an artifact that was never uploaded must not fail the
    # job: the Apple Silicon build may have been cancelled before it
    # produced anything.
    for step in job["steps"]:
        if str(step.get("uses", "")).startswith("actions/download-artifact"):
            name = step.get("with", {}).get("name", "")
            if "macos" in name:
                assert step.get("continue-on-error") is True, (
                    f"the download of {name} may fail: the build that "
                    "produces it can be cancelled"
                )


def test_the_macos_publisher_ignores_an_empty_result():
    """The publisher must not fail when no macOS installer was produced.

    The Apple Silicon build can be cancelled while it waits for a runner.
    The release is still worth publishing, and the job must say so
    instead of failing.
    """
    jobs = _workflow()["jobs"]
    script = ""
    for step in jobs["publish-macos"]["steps"]:
        script += step.get("run", "")

    assert "No native macOS installer was produced." in script
    # The script has to leave the release alone in that case.
    assert "exit 0" in script


def test_the_apple_silicon_build_has_a_fallback_runner():
    """The Apple Silicon build must have more than one runner to try.

    The standard Apple Silicon runners are cancelled after fifteen minutes
    when the fleet is at capacity, and a cancelled job produces nothing.
    The larger runners are Apple Silicon as well, but they need a spending
    limit, so they are the fallback for an account that has one.
    """
    job = _workflow()["jobs"]["macos-arm64"]

    runners = job["strategy"]["matrix"]["runner"]
    assert "macos-15" in runners
    assert "macos-26" in runners
    assert "macos-15-xlarge" in runners

    # Every runner uploads to the same artifact names, so whichever one gets
    # a machine provides the installers for the release.
    uploads = [
        step for step in job["steps"]
        if str(step.get("uses", "")).startswith("actions/upload-artifact")
    ]
    assert uploads, "the job has to upload its artifacts"
    for upload in uploads:
        assert upload["with"].get("overwrite") is True, (
            f"the upload of {upload['with'].get('name')} has to overwrite the "
            "artifact of the other runner"
        )

    # A failing runner must not stop the other one.
    assert job.get("continue-on-error") is True
    assert job["strategy"].get("fail-fast") is False


def test_the_universal2_merge_does_not_wait_for_an_apple_silicon_runner():
    """The universal2 merge runs on an Intel runner.

    The merge only combines the two bundles that were built elsewhere, so
    it does not need an Apple Silicon machine. Putting it on one would make
    it compete for the same scarce runners as the Apple Silicon build.
    """
    job = _workflow()["jobs"]["macos-universal2"]
    assert job["runs-on"] == "macos-15-intel"


def test_the_superseded_release_is_retired():
    """The workflow must be able to retire a superseded release.

    The published v0.1.0 installers contain a library that requires macOS
    15, so the arm64 bundle of that release does not start on anything
    older. The release and its assets have to go once the corrected
    release exists.

    Which releases are retired is an explicit, recorded decision. The list
    lives in ``.github/retire-releases.txt``, so a tag push can retire a
    broken release with the workflow's own token and without a personal
    access token; a manual run can name one more through the "supersede"
    input. A release that is named nowhere is never touched.
    """
    workflow = _workflow()
    jobs = workflow["jobs"]
    assert "retire-release" in jobs, (
        "the workflow has to be able to retire a superseded release"
    )
    job = jobs["retire-release"]

    # The retirement may only happen once the release of this run exists.
    assert "release" in job["needs"]
    condition = job.get("if", "")
    assert "needs.release.result == 'success'" in condition, (
        "the retirement must only happen after the release was published"
    )
    assert job.get("permissions", {}).get("contents") == "write"

    script = "".join(step.get("run", "") for step in job["steps"])
    assert "gh release delete" in script
    # The tag is part of the history and has to survive; only the release
    # and its assets are deleted.
    assert "--cleanup-tag" not in script, (
        "the tag of the retired release must not be deleted"
    )
    # The list is read from the repository, so the retirement does not need a
    # personal access token: the workflow token can delete a release.
    assert ".github/retire-releases.txt" in script
    assert "SUPERSEDE" in script


def test_the_retirement_never_deletes_the_release_of_the_current_run():
    """The release a run publishes has to survive its own run.

    The list of retired releases and the "supersede" input are both under
    the control of whoever prepares the run, and a mistake in either of them
    must not be able to take down the release that was just published.
    """
    job = _workflow()["jobs"]["retire-release"]
    script = "".join(step.get("run", "") for step in job["steps"])
    assert "$RELEASE_TAG" in script, (
        "the retirement must compare against the release of the current run"
    )


def test_the_retirement_list_names_the_broken_release():
    """The broken v0.1.0 release has to be listed for retirement.

    The list is the recorded decision that the release with the broken
    Apple Silicon installer is withdrawn, and it is what makes the
    retirement happen on a tag push.
    """
    path = ROOT / ".github" / "retire-releases.txt"
    assert path.is_file(), (
        "the workflow needs a list of the releases to retire"
    )
    tags = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            tags.append(line)
    assert "v0.1.0" in tags, (
        "the release whose Apple Silicon installer needs macOS 15 has to be "
        "listed for retirement"
    )
    for tag in tags:
        assert tag.startswith("v"), f"{tag} does not look like a release tag"


def test_the_workflow_offers_a_supersede_input():
    """The manual run has to offer the release to retire as an input."""
    workflow = _workflow()
    # PyYAML reads the "on" key of a workflow as the boolean True.
    triggers = workflow.get("on", workflow.get(True))
    inputs = triggers["workflow_dispatch"]["inputs"]
    assert "supersede" in inputs
    assert inputs["supersede"].get("default") == ""
    assert inputs["supersede"].get("required") is False


def _spec_function(name: str):
    """Load a single function out of the PyInstaller spec file.

    The spec is not an importable module: PyInstaller evaluates it with its
    own globals, so only the function under test is extracted.
    """
    path = PACKAGING / "pdfstudio.spec"
    tree = ast.parse(path.read_text(), filename=str(path))
    wanted = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    assert wanted, f"{name} is not defined in {path}"
    namespace = {"ROOT": ROOT}
    exec(compile(ast.Module(body=wanted, type_ignores=[]), str(path), "exec"), namespace)
    return namespace[name]


def _project_version() -> str:
    import tomllib

    with open(ROOT / "pyproject.toml", "rb") as fh:
        return tomllib.load(fh)["project"]["version"]


def test_spec_reads_the_version_from_the_project_metadata():
    """The version of the macOS bundle used to be written out in the spec
    file, and it was left at 0.1.0 while the project moved to 0.1.1: the
    Info.plist advertised an old version, and the installer looked like it
    belonged to a release that had already been superseded.
    """
    read_version = _spec_function("read_project_version")
    assert read_version() == _project_version()

    spec = (PACKAGING / "pdfstudio.spec").read_text()
    assert 'VERSION = "0.1.0"' not in spec, (
        "the spec still hard-codes the old version"
    )
    assert "VERSION = read_project_version()" in spec

