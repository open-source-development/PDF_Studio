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

The generated files are committed, because they are part of the application
and not a build output. A different Pillow or zlib version writes slightly
different PNG bytes, so a build must not regenerate them: every platform has
to ship the same bytes as the repository, and a build must not change the
working tree. The build scripts therefore call

```bash
.venv/bin/python packaging/build_assets.py --only-if-changed
```

which regenerates the assets only when `logo.png` changed or an output is
missing. The digest of the artwork is recorded in
`packaging/assets/logo.sha256` to decide that.

The installed desktop entry, Start-menu shortcut, MSI Add/Remove icon, and macOS
app bundle all use the generated PDF Studio icon.

## Linux / Ubuntu (.deb)

Build on Ubuntu 24.04 or a compatible Debian/Ubuntu x86_64 host:

```bash
cd "/path/to/pdf studio"
.venv/bin/pip install pyinstaller
sudo apt-get install -y patchelf       # rewrites the run path of the bundle
./packaging/linux/build_deb.sh
```

The script also needs the build tools of the bundled OCR runtime, because it
builds that runtime itself when it is not staged yet:

```bash
sudo apt-get install -y \
  autoconf automake build-essential cmake libjpeg-turbo8-dev libpng-dev \
  libtool pkg-config zlib1g-dev curl
```

Outputs:

```text
dist/pdfstudio_0.1.1_amd64.deb
dist/pdfstudio.deb
dist/pdfstudio_0.1.1_amd64.tar.gz
dist/pdfstudio.tar.gz
dist/pdfstudio_0.1.1_amd64.tar.xz
dist/pdfstudio.tar.xz
```

Install and launch from the application menu:

```bash
sudo apt install ./dist/pdfstudio.deb
```

The package installs to `/opt/pdfstudio`, adds `/usr/bin/pdfstudio`, registers a
desktop entry and PDF "Open with" association, and installs the icon in the
hicolor theme. It embeds Python, Qt, PyMuPDF, ONNX Runtime and the RapidOCR
models, so neither Python nor Tesseract has to be installed by the user. Tesseract
and LibreOffice are listed as optional suggestions, not dependencies; the
bundled OCR engine is the default working backend.

### The bundled OCR runtime

The installer has to carry its own Tesseract runtime, because a freshly
installed machine has none and the application would silently fall back to
nothing. The runtime is therefore part of the build, and the build fails when
it is missing:

```bash
# Builds the runtime when packaging/tesseract/stage does not exist yet.
packaging/tesseract/fetch_tesseract_source.sh 5.5.1
packaging/tesseract/build_tesseract.sh --static \
  --source "$PWD/tesseract-ocr-tesseract-5.5.1" \
  --output "$PWD/packaging/tesseract/stage"
```

The static build compiles Leptonica and libtiff from source into a private
prefix, so the staged executable needs nothing but the C runtime and can be
copied into the installer as a single file. `docs/TESSERACT.md` describes the
build in detail.

### The package has no library dependencies

The only package the installer depends on is `libc6`. Everything else — the XCB
client libraries, Wayland, the TIFF codec, the OpenGL dispatchers and the C++
runtime — is inside the application directory.

This is deliberate. A package that lists `libxcb-cursor0`, `libxcb-icccm4`,
`libxcb-image0`, `libxcb-keysyms1`, `libxcb-render-util0` and
`libxcb-xinerama0` cannot be installed on a minimal machine: `dpkg` refuses to
configure it and the application is left half-installed.

The bundling is done by `packaging/linux/bundle_system_libs.py`:

1. it removes the symbolic links PyInstaller leaves behind, so that every
   library has exactly one path inside the bundle,
2. it walks every ELF file in the frozen bundle and collects the libraries they
   need,
3. it copies the ones that are not already inside the bundle into
   `_internal/syslibs` (and the OpenGL dispatchers into `_internal/gllibs`),
4. it rewrites the run path of every file in the bundle so that the private
   copies are found,
5. it walks the bundle the way the dynamic loader would and reports anything
   that is still missing.

Three details make this work in practice:

- **The run path has to be written as `$ORIGIN/...`.** A plain relative path in
  `DT_RUNPATH` is interpreted relative to the current working directory, not
  relative to the file that carries it, so the application would only start
  from one particular directory.
- **A library may only have one path in the bundle.** PyInstaller keeps the
  real file of a library in the directory the wheel put it in and leaves a
  symbolic link to it in `_internal`. The loader may open the library through
  either name, and `$ORIGIN` is the directory the loader opened the file
  *from*, not the directory the file really lives in. A library that is opened
  through the link therefore gets a run path that points at the wrong
  directories and does not find its own dependencies — the application then
  fails with a missing `libEGL.so.1` or a missing XCB library even though
  both are inside the bundle. The build removes the links.
- **The OpenGL dispatchers are looked up in the operating system first.** They
  have to match the graphics driver of the machine, and a proprietary driver
  does not mix with a generic dispatch library from another release. The
  bundled copies are only a fallback for a machine that has no graphics stack
  at all.
- **One library is fetched from the Debian archive.** Qt's TIFF image plugin
  links against `libtiff.so.5`, which is no longer part of the current Ubuntu
  release. The exact file is downloaded from `archive.ubuntu.com` and unpacked
  into the bundle. Several candidate URLs are tried in order, because the
  archive drops a revision as soon as a security update replaces it, and a
  single pinned URL turns into a 404 the next time upstream publishes one.
  The build fails loudly if none of them works, so a bundle with a missing
  TIFF codec is never published.

The C runtime itself cannot be bundled. The dynamic loader, `libc` and the
other core objects have to match the kernel and the rest of the system. The
bundle is therefore built on Ubuntu 22.04 and needs glibc 2.35 or newer, so
it starts on Ubuntu 22.04 and on Ubuntu 24.04 and later; the only libraries it
expects from the operating system are `libc.so.6`, `libdl.so.2`, `libm.so.6`,
`libpthread.so.0`, `libresolv.so.2`, `librt.so.1` and `libutil.so.1`, all of
which are part of the `libc6` package. The build reads the symbol versions
out of every bundled ELF file and fails when one of them needs a newer glibc
than the floor, so a bundle that would not start on Ubuntu 22.04 is never
published.

### Checking that the installer is portable

`packaging/linux/test_minimal_container.sh` installs the package in a plain
Ubuntu container, which has glibc but no X11, no XCB, no Wayland and no
OpenGL, and then starts the installed application:

```bash
./packaging/linux/test_minimal_container.sh dist/pdfstudio_0.1.1_amd64.deb
```

### The portable archives

The same bundle is also published as a compressed archive, so it can run on a
machine where installing packages is not allowed:

```bash
tar -xJf pdfstudio.tar.xz          # or: tar -xzf pdfstudio.tar.gz
./pdfstudio/run.sh
```

Two compressions are produced. XZ compresses the binary payload noticeably
better and is the archive the release page points at; GZIP is kept as well,
because a minimal container image does not necessarily have the XZ
decompressor installed and cannot open a `.tar.xz` without it.

The build emits both, and both carry the same bundle: an XZ archive is a
compressed copy of the byte-identical directory that the GZIP archive carries,
so a user who picks the wrong one has not picked a different build.

`packaging/linux/test_portable_archive.sh` checks an archive the same way the
Debian package is checked. It unpacks it in a plain Ubuntu container, starts
the application, runs the bundled Tesseract, and confirms that the licence, the
source offer and the notices are inside the archive:

```bash
./packaging/linux/test_portable_archive.sh dist/pdfstudio_0.1.1_amd64.tar.xz
./packaging/linux/test_portable_archive.sh dist/pdfstudio_0.1.1_amd64.tar.gz
```

The archive is unpacked into a directory the script owns, so the test never
writes into the installed tree and can be run repeatedly.

The legal documents ship with the package. `LICENSE`, `NOTICE`,
`THIRD_PARTY_NOTICES` and the terms, privacy notice, licensing policy and
dependency inventory are installed in `/usr/share/doc/pdfstudio/`, alongside
the Debian `copyright` file. AGPL-3.0 sections 4 and 6 require the licence
and the Corresponding Source offer to reach every recipient of the object
code, and Apache-2.0, LGPL-3.0 and the BSD licences require their own text to
be distributed with the binary. The portable archive carries the same set.

The build ends by running the self-containment check on the frozen
application and by regenerating `dist/SHA256SUMS`. The build fails if the
bundle is missing a runtime component, so a broken package is never
published.

## Windows (.msi)

PyInstaller cannot produce a native Windows bundle from Linux by itself, because
the frozen application contains Windows-native DLLs. The MSI can nevertheless be
built on Linux: a Windows Python interpreter runs under Wine to freeze the
application, and the native msitools WiX compiler (`wixl`) turns that bundle
into an MSI.

There are two supported ways to build it.

### Building on Linux (Wine)

This is the path that was used to produce the installer in this workspace.

The build has three stages:

1. **Freeze the application.** A 64-bit Windows Python runs under Wine and
   executes PyInstaller with the shared `packaging/pdfstudio.spec`.
2. **Harvest the bundle.** `wixl-heat` turns the frozen directory into WiX XML
   with one component per file and a `PdfStudioFiles` component group.
3. **Compile the MSI.** `wixl` compiles the product definition and the
   harvested files into a single MSI with an embedded cabinet.

Prerequisites:

- Wine (`wine` and `wineboot`) with a 64-bit prefix
- The `wixl` and `wixl-data` packages from Debian, unpacked into a local
  prefix — no root access is needed
- The `msitools` package, for `msiextract` and `msiinfo`
- A Windows Tesseract runtime in `packaging/tesseract/stage-win`

Stage the Windows Tesseract runtime first. It is built from the MSYS2
MinGW-w64 packages, so no compiler is needed:

```bash
.venv/bin/python packaging/tesseract/fetch_windows_tesseract.py \
    --output packaging/tesseract/stage-win \
    --cache /tmp/opencode/msys2-cache
```

The MSYS2 packages are compressed with zstd, which a default Windows machine
does not have. The script unpacks them with the `zstandard` Python module when
it is installed and falls back to the `zstd` command line tool otherwise, so
`pip install zstandard` is enough to make it work everywhere.

Then prepare the Wine prefix and build:

```bash
# Unpacks Windows Python 3.12.10 into the prefix and creates .venv-windows.
packaging/windows/setup_wine_python.sh /tmp/opencode/wine64

# Freezes the application with PyInstaller under Wine.
packaging/windows/build_app_wine.sh /tmp/opencode/wine64

# Compiles the MSI from the frozen bundle.
WIXL_BIN=/tmp/opencode/tools/wixl/usr/bin \
    packaging/windows/build_msi_linux.sh build/windows-dist/pdfstudio dist
```

Outputs:

```text
dist/pdfstudio.msi
dist/pdfstudio_0.1.1_x64.msi
```

Three Wine quirks are handled inside the scripts and are worth knowing if you
extend them:

- Wine cannot initialise the Python standard streams when the output is
  redirected straight to a file. Every Wine command is piped through `tee`, and
  the exit status is read from `PIPESTATUS`.
- Wine 9 does not implement the `CopyFile2` Windows API, which CPython's
  `shutil.copy2` calls. The call aborts the process, which breaks `pip` and
  `setuptools`. `packaging/windows/wine_sitecustomize.py` replaces it with a
  plain read/write copy, and `setup_wine_python.sh` copies that file into the
  virtual environment's `site-packages`, where Python imports it automatically.
- The python.org Windows installer does not run under Wine. It needs a
  Windows Installer session and a progress window that Wine does not provide,
  and it exits with status 126 without installing anything.
  `setup_wine_python.sh` therefore unpacks the *embeddable* archive instead,
  which is a plain zip of the same interpreter. The embeddable package ships
  without `pip` and without the `venv` module, so the script bootstraps `pip`
  with `get-pip.py`, creates the environment with `virtualenv` (which seeds
  its own `pip`), and writes the `python312._pth` path files that the
  embeddable interpreter reads instead of `pyvenv.cfg`.

The `setup_wine_python.sh` script also has to translate the paths that the
Windows Python opens: a Linux path in a command-line argument is not
translated by Wine, so `winepath -w` is used for the requirements file and the
virtual environment. An already-initialised prefix is left alone, because
`wineboot` blocks while another Wine process still holds the prefix.

### Building on Windows

Prerequisites:

- Python 3.11 or newer
- WiX Toolset **v3.14** with `heat.exe`, `candle.exe`, and `light.exe` on `PATH`
- A virtual environment populated from `packaging/windows/requirements-build.txt`
- The Windows Tesseract runtime in `packaging/tesseract/stage-win`

The requirements file pins PySide6 6.8.3. This is deliberate: the 6.10.x Windows
wheel links an `icuuc.dll` that it does not ship, while 6.8.3 is self-contained.
It also pins a NumPy/OpenCV combination validated in this build, and it carries
`zstandard`, which the Tesseract fetcher needs to unpack the MSYS2 packages.

The Tesseract runtime has to be staged before the application is frozen.
Without it the bundle falls back to a Tesseract installed on the machine, and
a freshly installed Windows machine has none, so the build stops instead of
shipping an installer whose OCR does not work:

```powershell
.\.venv\Scripts\python.exe packaging\tesseract\fetch_windows_tesseract.py `
    --output packaging\tesseract\stage-win `
    --cache "$env:TEMP\msys2-cache"
```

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
dist\pdfstudio_0.1.1_x64.msi
```

This is the installer that the release publishes. It is built with the WiX
Toolset, so it has the full installer interface, the licence screen, the Start
menu and desktop shortcuts and the uninstall entries. The Linux/Wine path
below produces a working installer as well, but it has no installer interface,
so it is used as the reproducible recipe and as the artifact that can be built
without a Windows machine — not as the published download.

### What the MSI contains

Both build paths produce the same package. It packages the bundled RapidOCR
models, ONNX Runtime, PyMuPDF, Office/HTML export libraries, the full Qt
runtime, the MSVC C++ runtime, and the Windows Tesseract runtime with its
English language data.

The legal documents (`LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES` and the
terms, privacy notice, licensing policy and dependency inventory) are
installed in a `legal` folder next to the executable, because AGPL-3.0
sections 4 and 6 require the licence and the Corresponding Source offer to
reach every recipient, and Apache-2.0, LGPL-3.0 and the BSD licences require
their text to be distributed with the binary.

The frozen application also carries the JSON-RPC sidecar: `pdfstudio.exe
--bridge` serves the protocol documented in `docs/BRIDGE.md` without starting
the GUI, so a client can drive the engine through the binary it installed.

The build ends by running the self-containment check on the frozen
application and by regenerating `dist/SHA256SUMS`. The build fails if the
bundle is missing a runtime component, so a broken installer is never
published.

### Windows SmartScreen and "blocked" files

An unsigned MSI is a valid installer, but Windows SmartScreen may show
"Windows protected your PC" and an unknown-publisher warning. No build script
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
Microsoft's reputation process. Without a certificate, users can still run the
unsigned installer via **More info → Run anyway**, but that warning cannot be
removed by the app itself.

## macOS (.dmg and .pkg)

Build on macOS with the Xcode command-line tools. PyInstaller cannot cross-build
a native Qt/ONNX mac app from Linux.

macOS runs on two CPU architectures, and a PyInstaller bundle cannot serve both
at once: the Python interpreter, Qt, ONNX Runtime, PyMuPDF and OpenCV are all
downloaded as architecture-specific wheels. The build script therefore builds
the application once per architecture and can combine the two builds into a
single universal2 installer.

| Architecture | Macs | Build command |
| --- | --- | --- |
| `x86_64` | Intel | `./packaging/macos/build_macos.sh --arch x86_64` |
| `arm64` | Apple Silicon (M1 and later) | `./packaging/macos/build_macos.sh --arch arm64` |
| `universal2` | Both, in one file | `./packaging/macos/build_macos.sh --arch universal2` |
| `host` | The Mac you are on | `./packaging/macos/build_macos.sh` |

The script accepts a comma-separated list, so `--arch x86_64,arm64` builds both
native bundles.

### Building both architectures

Building `x86_64` on an Apple Silicon Mac needs Rosetta 2:

```bash
softwareupdate --install-rosetta
```

Rosetta translates the whole build — the Python interpreter, pip, PyInstaller
and the Tesseract compilation — so the wheels that pip resolves are the x86_64
ones. You need an x86_64 Python interpreter for this; the universal2 installer
from python.org provides one.

Building `arm64` on an Intel Mac is not possible, because Apple Silicon cannot
be emulated. To produce the universal2 bundle, build the two native bundles on
their own machines and copy them into `build/macos/x86_64` and
`build/macos/arm64`, then run `--arch universal2`.

The GitHub Actions workflow does exactly this: `macos-15-intel` builds the
Intel bundle, `macos-15` or `macos-15-xlarge` builds the Apple Silicon bundle,
and a third job on `macos-15-intel` combines them with `lipo`. The merge only
combines the two bundles that were built elsewhere, so it needs no Apple
Silicon machine of its own.

### Prerequisites

- Python 3.11 or newer for the target architecture
- Xcode command-line tools (`codesign`, `hdiutil`, `pkgbuild`, `productbuild`)
- Homebrew for build tools only (`autoconf`, `automake`, `libtool`, `pkg-config`). The bundled Tesseract runtime is built from source, statically, with the deployment target of the bundle — no Homebrew library is linked into the installer.

```bash
cd "/path/to/pdf studio"
chmod +x packaging/macos/build_macos.sh
./packaging/macos/build_macos.sh --arch arm64
```

The script creates a separate virtual environment per architecture
(`.venv` for the host, `.venv-macos-<arch>` for the others), because a virtual
environment belongs to exactly one architecture.

### The deployment-target floor

Each architecture has its own minimum macOS version, and the bundle is only
allowed to contain code that runs on it:

| Architecture | Minimum macOS | Python | PySide6-Essentials |
| --- | --- | --- | --- |
| `x86_64` (Intel) | 10.15 (Catalina) | 3.11 | 6.4.3 |
| `arm64` (Apple Silicon) | 11.0 (Big Sur) | 3.11 | 6.7.3 |

The pins live in `packaging/macos/dependency_floor.py`, which is the single
source of truth: `build_macos.sh` installs the requirements it produces, and
`check_dependency_floor.py` verifies the same set before a macOS build starts.

Three things enforce the floor:

- **The dependency set.** The wheels that ship universal2 binaries carry an
  x86_64 slice and an arm64 slice with different deployment targets, and a
  wheel built for a recent macOS targets a version far above the floor. The
  per-architecture pins keep every wheel inside it.
- **The thinning step.** The wheels that publish universal2 binaries are
  thinned with `lipo -thin` to the architecture being built, so the Intel
  bundle carries no Apple Silicon code and the Apple Silicon bundle carries no
  Intel code. A bundle therefore contains exactly one architecture.
- **The verification step.** `packaging/verify_bundle.py --expect-arch
  <arch>` reads the deployment target out of every Mach-O file in the built
  bundle and fails when a slice needs a newer macOS than the floor for that
  architecture. The check is per architecture, so an Intel slice that targets
  10.14 does not make an Apple Silicon bundle fail. `LSMinimumSystemVersion`
  in `Info.plist` is taken from the same floor, so the installer cannot
  promise a version the bundle does not support.

### Outputs

```text
dist/pdfstudio_0.1.1_x64.dmg
dist/pdfstudio_0.1.1_x64.pkg
dist/pdfstudio_0.1.1_arm64.dmg
dist/pdfstudio_0.1.1_arm64.pkg
dist/pdfstudio_0.1.1_universal2.dmg
dist/pdfstudio_0.1.1_universal2.pkg
dist/pdfstudio.dmg          (alias for the host architecture)
dist/pdfstudio.pkg          (alias for the host architecture)
```

The `.app` bundle contains the full runtime and its icon. The DMG includes an
Applications shortcut; the PKG installs the app into `/Applications` through a
proper installer window with a title, a welcome message and a summary. The
legal documents (`LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES` and the terms,
privacy notice, licensing policy and dependency inventory) are placed in
`PDF Studio.app/Contents/Resources/legal/`, because AGPL-3.0 sections 4 and 6
require the licence and the Corresponding Source offer to reach every
recipient of the object code, and Apache-2.0, LGPL-3.0 and the BSD licences
require their text to be distributed with the binary.

### The universal2 merge

`packaging/macos/merge_universal2.py` combines the two native bundles. Every
Mach-O image is merged with `lipo`; everything else (Python sources,
byte-code, ONNX models, trained data, icons, legal documents) is identical on
both sides and is copied once.

The merge fails loudly when a native library exists for only one
architecture, because such a file cannot be represented in a universal binary
and would silently break the application on the other Mac.

### Verifying the bundle

Every build is verified before the installer is produced. The verification
checks the files that actually have to be in the bundle — the Python runtime
and standard library, PySide6 and the Qt platform plugin, PyMuPDF, ONNX
Runtime, the RapidOCR models, Pillow, the Office export libraries, the
bundled Tesseract runtime with its English language data, and the legal
documents — and then runs the frozen executable to confirm it starts.

```bash
python packaging/verify_bundle.py "PDF Studio.app" --smoke-test --expect-arch universal2
```

The check runs on the other platforms too, which is how the Linux package and
the Windows installer are validated:

```bash
python packaging/verify_bundle.py dist/pdfstudio --smoke-test
```

### Signing and notarization

For distribution, set the Developer ID identities:

```bash
export PDFSTUDIO_CODESIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
export PDFSTUDIO_INSTALLER_IDENTITY="Developer ID Installer: Your Name (TEAMID)"
export PDFSTUDIO_NOTARY_PROFILE="notarytool-keychain-profile"
./packaging/macos/build_macos.sh --arch arm64
```

Without these, the build is ad-hoc signed and macOS Gatekeeper may require
Control-click → Open on first launch. Notarization cannot be performed on Linux.

## Current artifacts

The Linux and Windows artifacts built in this workspace are:

```text
dist/pdfstudio.deb
dist/pdfstudio_0.1.1_amd64.deb
dist/pdfstudio.tar.gz
dist/pdfstudio_0.1.1_amd64.tar.gz
dist/pdfstudio.tar.xz
dist/pdfstudio_0.1.1_amd64.tar.xz
dist/pdfstudio.msi
dist/pdfstudio_0.1.1_x64.msi
```

The MSI was built on Linux: a Windows Python ran under Wine to freeze the
application, and the native msitools WiX compiler (`wixl`) compiled the
installer. It was then installed successfully in a Wine prefix; its OCR engine
was exercised against the sample scan, and the installed application started
from `C:\Program Files\PDF Studio`. The MSVC C++ runtime is copied beside the
executable and beside the native PyMuPDF/ONNX Runtime/OpenCV modules, so a
clean Windows machine does not need the Visual C++ redistributable either.

The `.deb` payload was extracted and its frozen executable started
successfully. The package itself was installed with `dpkg -i` in a plain
Ubuntu container that has no X11, no XCB, no Wayland and no OpenGL packages,
and the installed application started there as well. The package depends on
`libc6` only; every other library is inside `/opt/pdfstudio`.

Neither installer requires Python or Tesseract on the target machine.

SHA-256 checksums for the current files are in `dist/SHA256SUMS`.

**No macOS `.dmg` or `.pkg` is present in this Linux workspace.** A genuine
native macOS application cannot be assembled by PyInstaller on Linux; the
included macOS script and GitHub Actions jobs produce it on macOS, one job per
CPU architecture. Do not use a renamed Linux or Windows bundle as a macOS
installer.

## CI

`.github/workflows/build-installers.yml` builds the `.deb`, the `.msi`, and the
macOS `.dmg` and `.pkg` on their native GitHub Actions runners:

| Job | Runner | Produces |
| --- | --- | --- |
| `test` | `ubuntu-24.04` | licence headers, static checks and the test suite |
| `dependency-floor` | `ubuntu-24.04` | the macOS dependency floor check (no artifact) |
| `linux-deb` | `ubuntu-24.04` (container `ubuntu:22.04`) | `pdfstudio_0.1.1_amd64.deb`, the portable archives |
| `windows-msi` | `windows-2022` | `pdfstudio_0.1.1_x64.msi` |
| `windows-msi-linux` | `ubuntu-24.04` | `pdfstudio_0.1.1_x64.msi` (check, not published) |
| `macos-arm64` | `macos-15`, `macos-26`, `macos-15-xlarge` | `pdfstudio_0.1.1_arm64.dmg`, `.pkg` |
| `macos-x64` | `macos-15-intel` | `pdfstudio_0.1.1_x64.dmg`, `.pkg` |
| `macos-universal2` | `macos-15-intel` | `pdfstudio_0.1.1_universal2.dmg`, `.pkg` |
| `release` | `ubuntu-24.04` | all installers with one `SHA256SUMS` |
| `publish-macos` | `ubuntu-24.04` | the native macOS installers, added to the published release |
| `publish-universal2` | `ubuntu-24.04` | the universal2 installers, added to the published release |
| `retire-release` | `ubuntu-24.04` | deletes a superseded release (manual runs only) |

The Apple Silicon runners are a scarce resource, and the standard one
(`macos-15`) is regularly cancelled after fifteen minutes with *"the job was
not acquired by a runner of type hosted"*. The job therefore tries several
labels in parallel — `macos-15`, `macos-26` and `macos-15-xlarge` — and
uploads to the same artifact names with `overwrite: true`, so whichever
runner gets a machine provides the installers. The two standard images are
free in a public repository but share the same capacity constraint; the
larger runner needs a valid payment method on the account and is billed.

The release is not allowed to depend on the macOS jobs. GitHub skips the
dependents of a *cancelled* job, so a cancelled Apple Silicon build would have
taken the whole release down with it; a *failed* job is harmless, because
`continue-on-error` makes it count as satisfied. The macOS installers are
therefore attached afterwards by `publish-macos`, which runs whenever the
release exists and attaches every installer it finds. The same holds for the
universal2 merge, which runs on an Intel runner: it only combines the two
bundles that were built elsewhere, so it does not compete for Apple Silicon
capacity either.

The `linux-deb` job runs inside an `ubuntu:22.04` container, because the
bundle has to be frozen against glibc 2.35 to start on Ubuntu 22.04 as well
as on 24.04. That image ships no Python at all — not even a `python3` — and
`actions/setup-python` cannot supply one, because it installs the
interpreter into the tool cache of the runner host, which the container
cannot see. The job therefore installs Python 3.12 from the deadsnakes PPA
with `packaging/ci/bootstrap_python.sh`, which publishes it as both `python`
and `python3`. The same script is used by `packaging/linux/Dockerfile.build`,
so the container image and the CI job cannot drift apart.

The `dependency-floor` job runs before the two macOS build jobs and needs no
macOS runner. It resolves the wheel closure each macOS architecture would
install — with `pip download --platform`, so nothing is installed — and reads
the deployment target out of every Mach-O slice in every wheel. A wheel whose
slice targets a newer macOS than the floor for its architecture fails the job
and the macOS builds never start. This is the check that stops the regression
that made the 0.1.0 Apple Silicon bundle require macOS 15: the dependency set
had drifted to versions whose slices are built for a much newer macOS than the
bundle's own deployment target. The pins it checks live in
`packaging/macos/dependency_floor.py`, and the same file supplies the
requirements that `packaging/macos/build_macos.sh` installs, so the check and
the build cannot disagree about what is in the bundle.

The dependency set was not the only reason for that failure. The bundled
Tesseract runtime was staged from Homebrew, and Homebrew builds its formulas
for the current macOS release, so the staged `libzstd` required macOS 15 on
its own. The macOS jobs therefore build the runtime from source, statically,
with the deployment target of the bundle, and `packaging/tesseract/build_tesseract.sh`
checks every Mach-O file of the stage against that deployment target before
the stage is allowed to travel into the bundle.

The `release` job needs every other job except `macos-universal2`, and only
three of them gate it: `test`, `linux-deb` and `windows-msi`, which are the
three installers the release promises. The others carry `continue-on-error`,
because their output is either a check rather than a published artifact
(`windows-msi-linux`, whose installer has the same file names as the native
one) or is built on demand (macOS, which cannot be built on a Linux machine at
all). A failed on-demand build must not stop an installable release from being
published.

The `windows-msi-linux` job runs on every tag as a check that the Windows
bundle can be produced without a Windows machine. Its installer is not merged
into the release: it carries the same file names as the native installer, and
only one Windows installer is published. The `release` job therefore fetches
each artifact by its exact name instead of by a glob, because a glob cannot
express "these four and not the others" and the two Windows jobs write files
with identical names. The checksum file is written once, by the `release` job,
so that the downloads are described by a single list.

`macos-universal2` is not a requirement of the `release` job either. Its
`lipo` merge of two roughly 250 MB application bundles takes about an hour on
GitHub's macOS runners, so the job is given 180 minutes and is allowed to
fail. The `macos-arm64` and `macos-x64` jobs already publish macOS installers,
so a failed merge must not stop an installable release from being published.

The universal2 installers are therefore added to the release by a separate
job, `publish-universal2`. It waits for `publish-macos` and for the merge,
and attaches the two universal2 files to the release that was already
published, regenerates `SHA256SUMS` and `RELEASE.txt` over the complete set of
installers and updates the release note. When the merge did not succeed the
job finds no universal2 file and leaves the release unchanged.

The native macOS installers are added the same way, by `publish-macos`. The
release itself is published as soon as the Linux and Windows installers are
ready; the macOS downloads join it afterwards, because a cancelled Apple
Silicon build must never hold the whole release hostage.

Release tagging or manual dispatch uploads the artifacts. The `release` job
publishes them as a real GitHub Release with the checksums and the generated
release notes. Signing secrets must be wired into the workflow for production
releases.

A manual run asks for the tag to build:

```
workflow_dispatch:
  inputs:
    tag:
      description: "Existing release tag to rebuild the installers for (e.g. v0.1.1)"
    supersede:
      description: "Release tag to retire once the new one is published (e.g. v0.1.0)"
```

The input matters. A manual run starts from a branch, so without it the
release would be published under the name of the branch and the artifacts would
be built from the branch instead of from the tag. The tag is passed to the
release notes through `PDFSTUDIO_RELEASE_TAG`, and the notes name it as the
commit the installers were built from.

The second input retires a superseded release. The `retire-release` job
deletes that release and its assets once the new one has been published, and
leaves the tag in place so the commit it points at stays reachable. The job
only runs when the release it publishes has succeeded: a tag push carries no
such input, and an empty input never deletes anything. It needs no personal
access token of its own — the workflow token already has write access to the
releases.

A release can also be retired by a tag push, without a personal access token
at all. The releases to withdraw are listed in `.github/retire-releases.txt`,
one tag per line, with `#` starting a comment. The file is the recorded
decision to withdraw a release, so it is read by the `retire-release` job on
every run: once the release of the current run exists, the named releases and
their assets are deleted. The tag of a retired release is kept, and the
release of the current run is never retired by its own run, so a mistake in
the list cannot take down the release that was just published.

The list is where the broken v0.1.0 release is named: its Apple Silicon
installer required macOS 15 and did not start on the systems the download
table promised, and v0.1.1 replaces it.

### The screenshots in the README

`.github/workflows/tests.yml` has a `screenshots` job. It renders the
pictures in `docs/screenshots/` from the application with
`scripts/capture_screenshots.py` and checks that every picture the README
shows exists, in the repository and in the fresh render, and has the
expected size. The bytes are not compared, because the exact pixels depend
on the Qt version of the runner.

The render uses Qt's offscreen platform plugin, which is not connected to a
window manager. That keeps the pictures reproducible: the same run produces
the same bytes on every machine, and the window cannot be resized behind
the script's back. See [`docs/SCREENSHOTS.md`](SCREENSHOTS.md).

### Diagnosing a failed build

A build script that fails reports *why* in its output, and that output is only
in the run log - and a run log can only be read by an account that has access
to the repository. The risky build steps therefore run through
`packaging/ci/with_diagnostics.py`:

```bash
python packaging/ci/with_diagnostics.py "Building the Debian package" \
    ./packaging/linux/build_deb.sh
```

The helper repeats the command's output while it is produced, so the step log
holds the whole build, and when the command fails it adds the end of that
output as an error annotation. Annotations are part of the public check
results, so the reason for a failure can be read with nothing but the public
API. The exit status of the command is preserved, so a failing build still
fails the step.

The native Windows build cannot use that helper, because it runs a PowerShell
script rather than a command. It does the same thing in PowerShell: the build
output is written to a file, and when the build fails the last forty lines
are published as one error annotation per line.

### The runtime libraries the build needs

The PySide6 wheel ships Qt itself, but not the graphics, font, input and image
stacks that Qt talks to, and PyInstaller only bundles the libraries that it
finds on the machine that freezes the application. A runner that does not have
them either fails to import PySide6 - `libglib-2.0.so.0` or `libEGL.so.1` is
usually the first one that is missed - or produces a bundle that cannot
resolve its own dependencies.

`packaging/ci/runtime-packages.txt` is the single list of those packages. It
is the complete closure of the shared libraries the frozen bundle uses, and
both the `test` job and the `linux-deb` job install it:

```bash
python packaging/ci/install_runtime_packages.py
```

The script, not `apt-get`, reads the file. A name on its own only works on
one release: Ubuntu 24.04 moved a set of libraries to the `t64` names
(`libglib2.0-0` became `libglib2.0-0t64`), while Ubuntu 22.04 still uses the
old ones. Each line in the file therefore names the alternatives for one
library, separated by `|`, and the script installs the first one the
configured archive can actually install:

```
libglib2.0-0|libglib2.0-0t64
```

The check for "can actually install" is `apt-cache policy`, not
`apt-cache show`. The old names survive in the 24.04 archive as transitional
packages with no version of their own, so `apt-cache show` succeeds and prints
nothing for them, while `apt-get install` refuses them with "Unable to
locate package". `apt-cache policy` reports the candidate version, which is
the question that matters. A line may also start with `?`, which marks a
package as optional: it is installed when the archive has it and skipped when
it does not.

Adding a dependency to the application means adding the library it needs to
that file as well, or the next build on a clean runner fails in a way that is
hard to read. When a library is renamed in a new Ubuntu release, add the new
name as an alternative rather than replacing the old one, because the Linux
bundle is built on 22.04 and has to run on 24.04 as well.

The bundle check reads the dynamic section of every ELF file in the bundle with
`objdump`, which is part of the `binutils` package; both jobs install it. A
machine without `objdump` cannot say that a library is missing, and the check
would report an incomplete bundle as a complete one, so the tool is required
rather than optional.

## Checking that an installer is self-contained

`packaging/verify_bundle.py` is the tool that backs the promise that a user
needs nothing but the installer. It accepts a macOS `.app`, a PyInstaller
one-folder output, the payload root of an extracted `.deb`, or the payload root
of an extracted MSI:

```bash
python packaging/verify_bundle.py "PDF Studio.app" --smoke-test
python packaging/verify_bundle.py /path/to/extracted/deb/opt/pdfstudio
```

The exit status is 0 only when every required component is present, so the
build scripts can use it as a gate.

The bundled Tesseract runtime is optional for a developer bundle, because the
application also works with a Tesseract installed on the machine. A released
installer must carry it, so the release builds pass `--require-tesseract`,
which turns the OCR runtime and the English language data into required
components:

```bash
python packaging/verify_bundle.py dist/pdfstudio --smoke-test --require-tesseract
```

On Linux it also walks the bundle the way the dynamic loader would and checks
that every library the files need is really inside the bundle. `ldd` is not
enough for that: it resolves the libraries against the machine the check runs
on, so a bundle that only works because the build host has the XCB libraries
installed would pass it.

## Checksums and release notes

`dist/SHA256SUMS` has to be regenerated whenever an installer is rebuilt. A
stale checksum file is worse than no checksum file at all, because it makes a
perfectly good download look tampered with.

```bash
python packaging/write_checksums.py
python packaging/write_release_notes.py
```

Both scripts are run by the build scripts and by the release job in the
continuous-integration workflow.

The release notes describe the exact files a user can download, so the file
names in the notes carry the version number. They are derived from
`pyproject.toml`, not hardcoded: when the version is bumped the notes
automatically list `pdfstudio_<version>_amd64.deb`, `pdfstudio_<version>_arm64.dmg`
and so on instead of the old names. This prevents the notes from describing
files that were never built.

## Function coverage

The frozen application includes:

- PySide6 UI and Qt SVG/print/network plugins
- PyMuPDF and its layout resources
- RapidOCR ONNX models and ONNX Runtime
- `pdf2docx`, `python-docx`, `openpyxl`, and `python-pptx` for Office import and
  export
- Pillow/image import/export support
- A native Tesseract 5.5.1 runtime with English language data

External tools remain optional by design:

- Tesseract is not required on any platform. The bundled RapidOCR engine provides
  local OCR out of the box, and the bundled Tesseract runtime provides the
  higher-accuracy backend. A system Tesseract is only used when the bundled one
  is absent.
- LibreOffice is optional for Office-to-PDF conversion. When present it is used
  for higher-fidelity Office import; without it, the built-in converter handles
  DOCX, XLSX, PPTX, text, HTML, and images. Legacy DOC/XLS/PPT/ODT/ODS/ODP/RTF
  import is detected and reported before that workflow starts.