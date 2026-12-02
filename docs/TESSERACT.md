# Tesseract OCR runtime

PDF Studio includes two OCR backends:

- **RapidOCR** is the default. Its ONNX Runtime and recognition models are
  bundled with the application, so a normal installation needs no OCR engine,
  package manager, or system-wide installation.
- **Tesseract** is an optional, bundled command-line backend. It is useful for
  compatibility with existing Tesseract workflows, additional language packs,
  and users who prefer Tesseract's recognition and page-layout behavior.

**RapidOCR remains the zero-install default for end users.** Tesseract is an
additional backend, not a prerequisite for launching PDF Studio or using OCR.

## Staged layout

The native build scripts produce one predictable tree on every platform:

```text
<output>/
├── bin/
│   ├── tesseract              # tesseract.exe on Windows
│   └── ...                    # required runtime DLLs on Windows
└── share/
    ├── tessdata/
    │   └── eng.traineddata
    └── tessdata_best/         # optional
```

The default output is `packaging/tesseract/stage/`. The build scripts do not
modify the extracted Tesseract source tree.

## Build from source

The commands below use the extracted Tesseract 5.5.1 tree. The scripts
validate its `VERSION` file and fail if it is not 5.5.1.

### Getting the source tree

The source tree is not part of the repository: it is a large upstream release,
and every installer has to be built from the same, pinned version. The helper
script downloads the tagged release archive, checks the version and unpacks
it:

```bash
chmod +x packaging/tesseract/fetch_tesseract_source.sh
source="$(packaging/tesseract/fetch_tesseract_source.sh 5.5.1 \
  "$PWD/tesseract-ocr-tesseract-5.5.1")"
```

The directory of the unpacked tree is printed on standard output. The archive
is cached in `build/tesseract-source/`, so a second call does not download it
again.

### The recommended static build (Linux)

`--static` compiles Leptonica 1.83.1 and libtiff 4.7.0 from source into a
private prefix and links Tesseract against them. The staged executable is
self-contained: on Linux it depends on nothing but `libc` and `libm`, so it can
be dropped into an installer as a single file with no RPATH surgery.

```bash
chmod +x packaging/tesseract/build_tesseract.sh
./packaging/tesseract/build_tesseract.sh \
  --source "$PWD/tesseract-ocr-tesseract-5.5.1" \
  --output "$PWD/packaging/tesseract/stage" \
  --static
```

The static build needs the JPEG, PNG and zlib development packages, because
the static archives of those libraries are linked into the executable:

```bash
sudo apt-get install -y \
  autoconf automake build-essential cmake libjpeg-turbo8-dev libpng-dev \
  libtool pkg-config zlib1g-dev
```

Add `--no-root` on Ubuntu or Debian to avoid any privileged package
installation. The missing development headers are fetched with
`apt-get download`, unpacked into a private sysroot, and every dependency is
compiled from source. This works on a machine without `sudo`:

```bash
./packaging/tesseract/build_tesseract.sh \
  --source "$PWD/tesseract-ocr-tesseract-5.5.1" \
  --output "$PWD/packaging/tesseract/stage" \
  --static --no-root
```

The resulting binary reports:

```text
tesseract 5.5.1
 leptonica-1.83.1
  libjpeg 8d (libjpeg-turbo 2.1.5) : libpng 1.6.43 : libtiff 4.7.0 : zlib 1.3
```

#### Why TIFF support matters

Leptonica must be built with TIFF support. Without it every Tesseract run
prints two errors before it starts:

```text
Error in pixReadMemTiff: function not present
Error in bmfCreate: font pixa not made
```

They are harmless for plain PNG scans, but they mean a TIFF scan — which is
what most multi-page office scanners produce — cannot be read at all. The
build scripts therefore configure Leptonica with `--with-libtiff
--with-jpeg --with-zlib`, and the verification step fails the build if the
messages appear.

The static build deliberately compiles libtiff itself with JPEG and zlib only.
The distribution archive of libtiff is built with JBIG, WebP, Zstandard, LERC,
libdeflate and LZMA, and the static archives for some of those are not
available everywhere, which makes the final link fail. Building libtiff from
source keeps the dependency set to `libjpeg` and `libz`.

### Linux (Ubuntu/Debian), system build

Without `--static`, the script installs the native build dependencies with
`apt-get`, builds Tesseract against the system Leptonica, and stages the
executable together with its non-core shared libraries.

```bash
chmod +x packaging/tesseract/build_tesseract.sh
./packaging/tesseract/build_tesseract.sh \
  --source "$PWD/tesseract-ocr-tesseract-5.5.1" \
  --output "$PWD/packaging/tesseract/stage"
```

Set `TESSERACT_SKIP_DEPENDENCY_INSTALL=1` when the dependencies are already
installed and the script must not invoke the package manager.

### macOS

The published installers use the static build on macOS as well. Homebrew
builds its formulas for the current macOS release, so a Homebrew library
linked into the bundle raises the minimum system version of the whole
installer with it — that is how the 0.1.0 Apple Silicon bundle ended up
requiring macOS 15. The static build therefore compiles every dependency
from source, with the deployment target of the bundle:

```bash
chmod +x packaging/tesseract/build_tesseract.sh
./packaging/tesseract/build_tesseract.sh \
  --source "$PWD/tesseract-ocr-tesseract-5.5.1" \
  --output "$PWD/packaging/tesseract/stage" \
  --static
```

Only the build tools come from Homebrew (`autoconf`, `automake`, `libtool`
and `pkg-config`); the compiler, CMake and make are part of the runner
image. zlib and libpng are built from source as well, because macOS has no
static archive of them outside the SDK and a Homebrew archive would be
built for the current release. The deployment target of the bundle is
taken from `PDFSTUDIO_MACOS_DEPLOYMENT_TARGET` (10.15 for Intel, 11.0 for
Apple Silicon).

The staged runtime is checked before it travels into the bundle: every
Mach-O file of the stage has to link against nothing but the libraries of
the operating system, and its deployment target must not be newer than the
one the bundle claims to support. A build that breaks either rule stops
with an error instead of producing an installer that cannot start on the
systems it promises.

Without `--static`, the script installs the native build dependencies with
Homebrew, builds with CMake, and adjusts the staged dylib load paths so the
runtime does not depend on Homebrew being installed on the user's Mac. That
path is kept for development; it is not used for the published installers.

### Windows

The script requires Visual Studio 2022 (MSVC) and CMake. It bootstraps vcpkg
when `VCPKG_ROOT` is not already set, installs Leptonica and the other native
dependencies, builds Tesseract, and stages `tesseract.exe` with its runtime
DLLs.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File `
  .\packaging\tesseract\build_tesseract.ps1 `
  --source "$PWD\tesseract-ocr-tesseract-5.5.1" `
  --output "$PWD\packaging\tesseract\stage"
```

The published Windows installers do not use this path: they ship the portable
MSYS2 runtime described below, which needs neither Visual Studio nor a
compiler.

An existing vcpkg checkout can be selected with `--vcpkg-root` or the
`VCPKG_ROOT` environment variable. The default vcpkg triplet is
`x64-windows`.

### The portable Windows runtime (MSYS2)

Building Tesseract with Visual Studio needs a Windows development machine, so
the Windows installers use the MinGW-w64 build from the MSYS2 repository
instead. `packaging/tesseract/fetch_windows_tesseract.py` downloads the
Tesseract package, resolves the complete DLL closure of `tesseract.exe` from
the import tables and stages the result in the same layout as the builds
above:

```bash
python packaging/tesseract/fetch_windows_tesseract.py \
  --output packaging/tesseract/stage-win \
  --cache /tmp/opencode/msys2-cache
```

The MinGW binaries are ordinary Windows x64 programs: they need no compiler
and no runtime redistributable on the target machine, because every DLL they
import is staged next to the executable.

The MSYS2 packages are compressed with zstd, which a default Windows machine
does not have. The script unpacks them with the `zstandard` Python module when
it is installed and falls back to the `zstd` command line tool otherwise, so
`pip install zstandard` is enough to make it work everywhere. The Windows
build requirements already contain that module.

Both scripts support `--help`. The shell script also accepts the two directory
arguments positionally; named `--output` and `--source` arguments are
recommended in CI.

## Runtime resolution

`pdf_studio.services.tesseract_runtime` resolves the native runtime without
importing or executing it. The order is:

1. **Application resources.** In a PyInstaller build, the runtime is read from
   `sys._MEIPASS/pdf_studio/tesseract` (with compatibility checks for the
   application resources and an interpreter-adjacent `tesseract` directory).
2. **`PDF_STUDIO_HOME` override.** The portable tree belongs at
   `PDF_STUDIO_HOME/tesseract`, using the same `bin/` and `share/` layout as
   the staged build. A tree placed directly in `PDF_STUDIO_HOME` is also
   accepted.
3. **Source checkout.** When the application runs straight from a repository,
   the staged runtime in `packaging/tesseract/stage` is used. No environment
   variable is needed.
4. **System installation.** The executable is found with
   `shutil.which("tesseract")`; the executable name is platform-correct
   (`tesseract.exe` on Windows).

Language data is resolved in the same bundled/override/checkout/system order.
An explicit `TESSDATA_PREFIX` outranks a runtime that was merely discovered.
The runtime helper checks the staged `share/tessdata` directories, the standard
Tesseract installation locations, and `TESSDATA_PREFIX` for system
installations. The selected directory must contain `eng.traineddata` before
the English backend is reported as available.

The installer build copies the stage into the frozen application's payload:

- Debian: `/opt/pdfstudio/_internal/pdf_studio/tesseract/`
- Windows MSI: the application `_internal/pdf_studio/tesseract/` directory
- macOS app: `Contents/Frameworks/pdf_studio/tesseract/` for binaries and
  `Contents/Resources/pdf_studio/tesseract/` for language data

The Windows build reads `packaging/tesseract/stage-win`; the Linux and macOS
builds read `packaging/tesseract/stage`. The PyInstaller specification
follows the platform when the variable `PDFSTUDIO_TESSERACT_STAGE` is not set,
and a release build fails when the stage is missing, because an installer
without the OCR runtime would silently fall back to a system Tesseract.

The application bundle is self-contained; users do not need a system-wide
Tesseract installation.

## Additional languages

Tesseract language models are separate `*.traineddata` files. The official
repositories are:

- [`tessdata_fast`](https://github.com/tesseract-ocr/tessdata_fast) (smaller,
  faster models; the default for this build)
- [`tessdata`](https://github.com/tesseract-ocr/tessdata) (standard models)
- [`tessdata_best`](https://github.com/tesseract-ocr/tessdata_best) (larger,
  slower models)

To add a language to an installer:

1. Download its `*.traineddata` file from one of the official repositories.
2. Copy it into `packaging/tesseract/stage/share/tessdata/` before rebuilding
   the PyInstaller application and installer.
3. Ensure `eng.traineddata` remains in the same directory for the English
   backend.

For a portable, non-installed copy, place language files in:

```text
PDF_STUDIO_HOME/tesseract/share/tessdata/
```

Use the build scripts' optional `--tessdata-best DIR` argument to stage a
separate `share/tessdata_best/` directory. The best models are not selected
automatically; choose them explicitly in the OCR workflow.

## Licensing

The bundled components retain their upstream licenses:

- **Tesseract 5.5.1:** Apache License 2.0
  (<https://github.com/tesseract-ocr/tesseract/blob/5.5.1/LICENSE>)
- **Leptonica:** BSD 2-Clause License
  (<https://github.com/DanBloomberg/leptonica/blob/master/README.md>)
- **Tesseract trained data (`tessdata_fast`, `tessdata`, and
  `tessdata_best`):** Apache License 2.0
  (<https://github.com/tesseract-ocr/tessdata_fast/blob/main/LICENSE>)

Distributions that redistribute these files must retain the applicable license
and attribution notices.
