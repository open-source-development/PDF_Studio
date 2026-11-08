# Packaging PDF Studio

The installers bundle the application and its Python/Qt runtime. Users do not
need Python, PySide6, PyMuPDF, or the export libraries installed separately.

## Branding

`logo.png` in the repository root is the source artwork. Run:

```bash
.venv/bin/python packaging/build_assets.py
```

This generates:

- `src/pdf_studio/assets/branding/app-icon.png` — the window/taskbar icon
- `src/pdf_studio/assets/branding/logo.png` — the source lock-up
- `packaging/assets/pdfstudio.png` and `packaging/assets/icons/hicolor/**` —
  Linux launcher icons
- `packaging/assets/pdfstudio.ico` — Windows executable and MSI icon
- `packaging/assets/pdfstudio.icns` — macOS application icon

The installed desktop entry, Start-menu shortcut, MSI Add/Remove icon, and macOS
app bundle all use the generated PDF Studio icon.

## Linux / Ubuntu (.deb)

Build on Ubuntu 24.04 or a compatible Debian/Ubuntu x86_64 host:

```bash
cd "/path/to/pdf studio"
.venv/bin/pip install pyinstaller
./packaging/linux/build_deb.sh
```

Outputs:

```text
dist/pdfstudio_0.1.0_amd64.deb
dist/pdfstudio.deb
```

Install and launch from the application menu:

```bash
sudo apt install ./dist/pdfstudio.deb
```

The package installs to `/opt/pdfstudio`, adds `/usr/bin/pdfstudio`, registers a
desktop entry and PDF “Open with” association, and installs the icon in the
hicolor theme. It embeds Python, Qt, PyMuPDF, ONNX Runtime and the RapidOCR
models, so neither Python nor Tesseract has to be installed by the user. Tesseract
and LibreOffice are listed as optional suggestions, not dependencies; the
bundled OCR engine is the default working backend.

## Windows (.msi)

Build on Windows. PyInstaller cannot produce a native Windows bundle from Linux.

Prerequisites:

- Python 3.11 or newer
- WiX Toolset **v3.14** with `heat.exe`, `candle.exe`, and `light.exe` on `PATH`
- A virtual environment populated from `packaging/windows/requirements-build.txt`

The requirements file pins PySide6 6.8.3. This is deliberate: the 6.10.x Windows
wheel links an `icuuc.dll` that it does not ship, while 6.8.3 is self-contained.
It also pins a NumPy/OpenCV combination validated in this build.

From PowerShell in the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r packaging\windows\requirements-build.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\packaging\windows\build_msi.ps1
```

Outputs:

```text
dist\pdfstudio.msi
dist\pdfstudio_0.1.0_x64.msi
```

The MSI installs to `%ProgramFiles%\PDF Studio`, creates Start-menu and desktop
shortcuts, registers PDF “Open with” support without stealing the default PDF
handler, and sets the Add/Remove Programs icon. It packages the bundled
RapidOCR models, ONNX Runtime, PyMuPDF, Office/HTML export libraries, and the
full Qt runtime.

### Windows SmartScreen and “blocked” files

An unsigned MSI is a valid installer, but Windows SmartScreen may show
“Windows protected your PC” and an unknown-publisher warning. No build script
can guarantee bypassing that reputation system. To distribute without that
warning you need a trusted Authenticode code-signing certificate (OV or EV) and
download reputation. The build script will sign the executable and MSI when you
provide:

```powershell
$env:PDFSTUDIO_SIGN_CERT = "C:\path\to\certificate.pfx"
$env:PDFSTUDIO_SIGN_PASSWORD = "certificate-password"
.\packaging\windows\build_msi.ps1
```

It uses SHA-256 with an RFC 3161 timestamp server and verifies the signature.
For public distribution, prefer an EV certificate and submit the installer to
Microsoft’s reputation process. Without a certificate, users can still run the
unsigned installer via **More info → Run anyway**, but that warning cannot be
removed by the app itself.

## macOS (.dmg and .pkg)

Build on macOS with Xcode command-line tools. PyInstaller cannot cross-build a
native Qt/ONNX mac app from Linux.

```bash
cd "/path/to/pdf studio"
.venv/bin/pip install -e ".[dev]" pyinstaller
chmod +x packaging/macos/build_macos.sh
./packaging/macos/build_macos.sh
```

Outputs:

```text
dist/PDF Studio.app
dist/pdfstudio.dmg
dist/pdfstudio.pkg
```

The `.app` bundle contains the full runtime and its icon. The DMG includes an
Applications shortcut; the PKG installs the app into `/Applications`.

For distribution, set the Developer ID identities:

```bash
export PDFSTUDIO_CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
export PDFSTUDIO_INSTALLER_IDENTITY="Developer ID Installer: Your Name (TEAMID)"
export PDFSTUDIO_NOTARY_PROFILE="notarytool-keychain-profile"
./packaging/macos/build_macos.sh
```

Without these, the build is ad-hoc signed and macOS Gatekeeper may require
Control-click → Open on first launch. Notarization cannot be performed on Linux.

**No macOS `.dmg` or `.pkg` is present in this Linux workspace.** A genuine
native macOS application cannot be assembled by PyInstaller on Linux; the
included macOS script and GitHub Actions job produce it on macOS. Do not use a
renamed Linux or Windows bundle as a macOS installer.

## Current artifacts

The Linux and Windows artifacts built in this workspace are:

```text
dist/pdfstudio.deb
dist/pdfstudio_0.1.0_amd64.deb
dist/pdfstudio.msi
dist/pdfstudio_0.1.0_x64.msi
```

The MSI was built from a self-contained Windows PyInstaller bundle and installed
successfully in a clean Wine prefix; its OCR engine was exercised against the
sample scan. The MSVC C++ runtime is copied beside the executable and beside the
native PyMuPDF/ONNX Runtime/OpenCV modules, so a clean Windows machine does not
need the Visual C++ redistributable either. The `.deb` payload was extracted and
its frozen executable started successfully. Neither installer requires Python
or Tesseract on the target machine.

SHA-256 checksums for the current files are in `dist/SHA256SUMS`.

## CI

`.github/workflows/build-installers.yml` builds the .deb, .msi, .dmg, and .pkg on
their native GitHub Actions runners. Release tagging or manual dispatch uploads
the four artifacts. Signing secrets must be wired into the workflow for
production releases.

## Function coverage

The frozen application includes:

- PySide6 UI and Qt SVG/print/network plugins
- PyMuPDF and its layout resources
- RapidOCR ONNX models and ONNX Runtime
- `pdf2docx`, `python-docx`, `openpyxl`, and `python-pptx` for Office import and
  export
- Pillow/image import/export support

External tools remain optional by design:

- Tesseract is not required on any platform. The bundled RapidOCR engine provides
  local OCR out of the box. Tesseract is only an optional higher-accuracy backend
  when its command, language data, and Python wrapper are present.
- LibreOffice is optional for Office-to-PDF conversion. When present it is used
  for higher-fidelity Office import; without it, the built-in converter handles
  DOCX, XLSX, PPTX, text, HTML, and images. Legacy DOC/XLS/PPT/ODT/ODS/ODP/RTF
  import is detected and reported before that workflow starts.
