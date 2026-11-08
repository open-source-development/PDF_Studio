# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller definition shared by the Linux, Windows and macOS builds.

Build on the target operating system. PyInstaller cannot cross-compile a
native Qt/ONNX bundle: the Windows MSI must be built on Windows and the macOS
DMG/PKG on macOS.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
ASSETS = ROOT / "packaging" / "assets"
APP_NAME = "PDF Studio"
APP_ID = "com.pdfstudio.app"
VERSION = "0.1.0"

# Runtime package data (Lucide SVGs and the designed brand icon).
datas = [(str(SRC / "pdf_studio" / "assets"), "pdf_studio/assets")]
binaries = []
hiddenimports = [
    "PySide6.QtSvg",
    "PySide6.QtPrintSupport",
    "PySide6.QtNetwork",
    "pymupdf",
    "fitz",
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
            "LSMinimumSystemVersion": "11.0",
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
