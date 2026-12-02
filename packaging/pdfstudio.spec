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

# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller definition shared by the Linux, Windows and macOS builds.

PyInstaller cannot cross-compile a native Qt/ONNX bundle, because the frozen
application contains architecture-specific native libraries. The Windows bundle
is therefore frozen by a Windows Python interpreter, which can run under Wine
on Linux; the macOS bundle has to be frozen on macOS.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
ASSETS = ROOT / "packaging" / "assets"

# The native Tesseract runtime is staged per platform. The build scripts
# point PDFSTUDIO_TESSERACT_STAGE at the right directory; without that
# variable the stage follows the platform, so a plain PyInstaller run on
# Windows uses the Windows stage instead of the Linux one.
if "PDFSTUDIO_TESSERACT_STAGE" in os.environ:
    TESSERACT_STAGE = Path(os.environ["PDFSTUDIO_TESSERACT_STAGE"])
elif sys.platform == "win32":
    TESSERACT_STAGE = ROOT / "packaging" / "tesseract" / "stage-win"
else:
    TESSERACT_STAGE = ROOT / "packaging" / "tesseract" / "stage"

APP_NAME = "PDF Studio"
APP_ID = "com.pdfstudio.app"


def read_project_version() -> str:
    """Read the version from pyproject.toml.

    The version used to be written out here, and it was left at 0.1.0 while
    the project moved to 0.1.1: the Info.plist of the macOS bundle then
    advertised an old version, and the installer looked like it belonged to
    a release that had already been superseded. The project metadata is the
    single place where the version is defined, so it is read from there.
    """
    pyproject = ROOT / "pyproject.toml"
    try:
        text = pyproject.read_text(encoding="utf-8")
    except OSError:
        return "0.0.0"
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("version"):
            _, _, value = stripped.partition("=")
            value = value.strip().strip('"').strip("'")
            if value:
                return value
    return "0.0.0"


VERSION = read_project_version()

# Runtime package data (Lucide SVGs and the designed brand icon).
datas = [(str(SRC / "pdf_studio" / "assets"), "pdf_studio/assets")]
binaries = []
hiddenimports = [
    "PySide6.QtSvg",
    "PySide6.QtPrintSupport",
    "PySide6.QtNetwork",
    "pymupdf",
    "fitz",
    # The JSON-RPC sidecar is not reachable from the application's import graph
    # (nothing in the UI imports it), so PyInstaller would otherwise drop it and
    # a released binary could not serve the protocol documented in
    # docs/BRIDGE.md through `--bridge`.
    "pdf_studio.bridge",
]

# OCR models, ONNX Runtime DLLs, and Office-export data live outside normal
# import analysis. collect_all keeps those optional-but-essential workflows in
# the frozen application.
for package in (
    "pymupdf",
    "rapidocr_onnxruntime",
    "onnxruntime",
    "pdf2docx",
    "docx",
    "openpyxl",
    "pptx",
    "pytesseract",
):
    try:
        package_datas, package_binaries, package_hidden = collect_all(package)
    except Exception as exc:  # pragma: no cover - build-time guard
        print(f"warning: could not collect {package}: {exc}")
        continue
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

# The licence, the copyright notice and the third-party notices have to travel
# with every build. Apache-2.0, LGPL-3.0 and the BSD licences all require their
# text to be shipped, and AGPL-3.0 requires the licence and the source offer
# to reach every recipient of the object code, so these files are bundled next
# to the application.
for legal_file in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES"):
    legal_path = ROOT / legal_file
    if legal_path.is_file():
        datas.append((str(legal_path), "pdf_studio/legal"))
    else:
        print(f"warning: {legal_path} is missing; it should ship with the build.")

# The terms, the privacy notice, the licensing policy and the dependency
# inventory are shipped as well, so that an installed copy explains how the
# application may be used.
for legal_file in (
    "TERMS.md",
    "PRIVACY.md",
    "LICENSING.md",
    "THIRD_PARTY_INVENTORY.md",
):
    legal_path = ROOT / "docs" / legal_file
    if legal_path.is_file():
        datas.append((str(legal_path), "pdf_studio/legal"))

# The native Tesseract binary is not a Python package, so it is copied into
# the frozen application directly from the staged tree. The build scripts
# choose the directory that matches the target platform.
if TESSERACT_STAGE.is_dir():
    datas.append((str(TESSERACT_STAGE), "pdf_studio/tesseract"))
else:
    print(
        f"warning: no Tesseract stage at {TESSERACT_STAGE}; the bundle will "
        f"only find a Tesseract that is installed on the machine."
    )

if sys.platform == "win32":
    icon_file = str(ASSETS / "pdfstudio.ico")
    # PySide6 ships the MSVC C++ runtime beside its Qt DLLs, but PyMuPDF and
    # ONNX Runtime load their native modules from separate directories. Put a
    # copy in the frozen application root so a clean Windows machine does not
    # need the Visual C++ redistributable installed separately.
    import PySide6

    pyside_dir = Path(PySide6.__file__).parent
    for dll_name in ("MSVCP140.dll", "MSVCP140_1.dll", "MSVCP140_2.dll"):
        dll_path = pyside_dir / dll_name
        if not dll_path.is_file():
            continue
        # Keep a copy beside every native package that links the MSVC C++
        # runtime. Windows does not search sibling directories for dependent
        # DLLs, and a clean machine may not have the VC++ redistributable.
        for destination in (
            ".",
            "onnxruntime/capi",
            "pymupdf",
            "pyclipper",
            "cv2",
        ):
            binaries.append((str(dll_path), destination))
elif sys.platform == "darwin":
    icon_file = str(ASSETS / "pdfstudio.icns")
else:
    icon_file = str(ASSETS / "pdfstudio.png")

analysis = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(SRC)],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "pytest",
        "pytest_qt",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="pdfstudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=icon_file,
)

collection = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="pdfstudio",
)

if sys.platform == "darwin":
    # The minimum macOS version the bundle claims to support. The value has
    # to match the deployment target of the binaries inside the bundle: a
    # bundle that says 10.15 but ships a library built for macOS 15 fails to
    # launch with "cannot be opened because the developer cannot be
    # verified" or a dyld error, which looks like a broken download rather
    # than an unsupported system.
    #
    # The build script exports the target for the architecture being built.
    # A direct PyInstaller run without that variable uses 11.0, which is the
    # oldest system that the current dependency wheels support.
    MINIMUM_SYSTEM_VERSION = os.environ.get(
        "PDFSTUDIO_MACOS_MINIMUM_SYSTEM_VERSION", "11.0"
    )

    app = BUNDLE(
        collection,
        name=f"{APP_NAME}.app",
        icon=str(ASSETS / "pdfstudio.icns"),
        bundle_identifier=APP_ID,
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": APP_NAME,
            "CFBundleName": APP_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "CFBundleExecutable": "pdfstudio",
            "CFBundleIconFile": "pdfstudio.icns",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "LSMinimumSystemVersion": MINIMUM_SYSTEM_VERSION,
            "NSHighResolutionCapable": True,
            "CFBundleDocumentTypes": [
                {
                    "CFBundleTypeName": "PDF document",
                    "CFBundleTypeRole": "Editor",
                    "LSHandlerRank": "Alternate",
                    "CFBundleTypeExtensions": ["pdf"],
                }
            ],
        },
    )
