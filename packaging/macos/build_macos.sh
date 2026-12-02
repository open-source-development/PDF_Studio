#!/usr/bin/env bash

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

# Build PDF Studio.app, pdfstudio.dmg and pdfstudio.pkg on macOS.
#
# The installer is self-contained: the Python runtime, Qt, PyMuPDF, ONNX
# Runtime with the RapidOCR models, and a Tesseract OCR runtime with English
# language data all travel inside the bundle. A user never has to install
# Python, Tesseract or any other library.
#
# Architectures
# -------------
# macOS runs on two CPU architectures, and a PyInstaller bundle cannot serve
# both at once: the Python interpreter, Qt, ONNX Runtime, PyMuPDF and OpenCV
# are all downloaded as architecture-specific wheels. This script therefore
# builds the application once per architecture and can combine the two builds
# into a single universal2 installer.
#
#   x86_64       Intel Macs
#   arm64        Apple Silicon (M1 and later)
#   universal2   one bundle that runs natively on both
#
# Building x86_64 on an Apple Silicon Mac needs Rosetta 2
# (softwareupdate --install-rosetta). Building arm64 on an Intel Mac is not
# possible, because Apple Silicon cannot be emulated.
#
# Requirements
# ------------
#   * Xcode command-line tools (codesign, hdiutil, pkgbuild, productbuild)
#   * Python 3.11+ for each target architecture
#   * Homebrew and a C/C++ toolchain for the bundled Tesseract build
#
# Signing is optional for local testing. For distribution, set:
#   PDFSTUDIO_CODESIGN_IDENTITY="Developer ID Application: ..."
#   PDFSTUDIO_INSTALLER_IDENTITY="Developer ID Installer: ..."
# and optionally:
#   PDFSTUDIO_NOTARY_PROFILE="notarytool keychain profile"
# Without these, the build is ad-hoc signed and is not a substitute for Apple
# notarization or Gatekeeper approval.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

APP_NAME="PDF Studio"
BUNDLE_ID="com.pdfstudio.app"
PYTHON_MIN_MINOR=11
TESSERACT_VERSION="5.5.1"

# macOS deployment targets. These are the minimum versions the installer
# promises to support. The binaries in the bundle are built with these targets
# so they actually load on those systems.
# x86_64: 10.15 (Catalina) - first Intel 64-bit only macOS
# arm64:  11.0 (Big Sur)     - first Apple Silicon macOS
MACOSX_DEPLOYMENT_TARGET_X86_64="10.15"
MACOSX_DEPLOYMENT_TARGET_ARM64="11.0"

DIST="$ROOT/dist"
BUILD_ROOT="$ROOT/build/macos"
PACKAGING="$ROOT/packaging"
MERGE_TOOL="$PACKAGING/macos/merge_universal2.py"
VERIFY_TOOL="$PACKAGING/verify_bundle.py"
TESSERACT_SCRIPT="$PACKAGING/tesseract/build_tesseract.sh"

# --- options --------------------------------------------------------------
ARCHS="host"
SKIP_TESSERACT=0
SKIP_VERIFY=0
NOTARIZE=1
PYTHON_OVERRIDE="${PDFSTUDIO_PYTHON:-}"
JOBS="${BUILD_JOBS:-}"

usage() {
    cat <<'EOF'
Usage: build_macos.sh [options]

Options:
  --arch LIST       Architectures to build. LIST is a comma-separated list of
                    host, x86_64, arm64 and universal2. The default is host.
  --skip-tesseract  Reuse the Tesseract stage that is already on disk instead
                    of rebuilding it.
  --skip-verify     Do not run the self-containment verification.
  --no-notarize     Do not submit the build to Apple for notarization.
  -h, --help        Show this help.

Environment variables:
  PDFSTUDIO_CODESIGN_IDENTITY    Developer ID Application identity.
  PDFSTUDIO_INSTALLER_IDENTITY   Developer ID Installer identity.
  PDFSTUDIO_NOTARY_PROFILE       notarytool keychain profile.
  PDFSTUDIO_PYTHON               Python interpreter to build the virtual
                                 environment with.
  BUILD_JOBS                    Parallel jobs for the Tesseract build.
  PDFSTUDIO_MACOS_DEPLOYMENT_TARGET_X86_64  Deployment target for x86_64 (default: 10.15).
  PDFSTUDIO_MACOS_DEPLOYMENT_TARGET_ARM64   Deployment target for arm64 (default: 11.0).
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --arch)
            [[ $# -ge 2 ]] || { echo "error: --arch requires a value" >&2; exit 2; }
            ARCHS="$2"
            shift 2
            ;;
        --arch=*)
            ARCHS="${1#*=}"
            shift
            ;;
        --skip-tesseract)
            SKIP_TESSERACT=1
            shift
            ;;
        --skip-verify)
            SKIP_VERIFY=1
            shift
            ;;
        --no-notarize)
            NOTARIZE=0
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "error: unknown option $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

log() {
    echo "[macOS] $*"
}

fail() {
    echo "[macOS] error: $*" >&2
    exit 1
}

# --- host detection -------------------------------------------------------
if [[ "$(uname -s)" != "Darwin" ]]; then
    fail "this script must run on macOS; PyInstaller cannot cross-build a macOS app."
fi

HOST_ARCH="$(uname -m)"
case "$HOST_ARCH" in
    arm64|x86_64) ;;
    *) fail "unsupported host architecture $HOST_ARCH" ;;
esac

for tool in codesign hdiutil pkgbuild productbuild; do
    command -v "$tool" >/dev/null 2>&1 || fail "$tool is missing; install the Xcode command-line tools."
done

# --- helpers --------------------------------------------------------------

# Run a command under a specific CPU architecture. On the native architecture
# the command is started unchanged; on the other one macOS transparently
# translates it through Rosetta 2.
run_for() {
    local arch="$1"
    shift
    case "$arch" in
        "$HOST_ARCH")
            "$@"
            ;;
        x86_64)
            command -v arch >/dev/null 2>&1 || fail "the arch command is missing."
            arch -x86_64 "$@"
            ;;
        arm64)
            fail "arm64 cannot be built on an Intel Mac; run this on an Apple Silicon Mac."
            ;;
        *)
            fail "unsupported architecture $arch"
            ;;
    esac
}

# The Python version an architecture's bundle has to be built with. The
# floor specification (packaging/macos/dependency_floor.py) is the single
# source of truth: PySide6 6.4.3, the last release that still runs on
# Catalina, requires Python <3.12, so the Intel bundle has to be built with
# Python 3.11.
python_version_for_arch() {
    local arch="$1"
    local python
    # The floor module is pure standard library, so the interpreter that
    # asks the question does not have to be the one that answers it. The
    # system python3 is used so the question can be asked before the
    # project's own virtual environment exists.
    for python in "${PYTHON_OVERRIDE:-}" python3 /usr/bin/python3; do
        [[ -n "$python" ]] || continue
        local resolved
        resolved="$(command -v "$python" 2>/dev/null || true)"
        [[ -n "$resolved" ]] || continue
        local version
        version="$("$resolved" "$PACKAGING/macos/dependency_floor.py" \
            --python-version "$arch" 2>/dev/null || true)"
        if [[ -n "$version" ]]; then
            printf '%s' "$version"
            return 0
        fi
    done
    return 1
}

# Find a Python interpreter that runs natively under the requested
# architecture. A universal2 interpreter is usable for both.
find_python_for() {
    local arch="$1"
    local want_version
    want_version="$(python_version_for_arch "$arch")" || want_version=""
    local candidates=(
        "$PYTHON_OVERRIDE"
        python3
        python3.13
        python3.12
        python3.11
        /usr/local/bin/python3
        /opt/homebrew/bin/python3
        /usr/bin/python3
    )
    local candidate resolved machine version
    for candidate in "${candidates[@]}"; do
        [[ -n "$candidate" ]] || continue
        resolved="$(command -v "$candidate" 2>/dev/null || true)"
        [[ -n "$resolved" ]] || continue
        machine="$(run_for "$arch" "$resolved" -c 'import platform;print(platform.machine())' 2>/dev/null || true)"
        [[ "$machine" == "$arch" ]] || continue
        # Enforce the architecture's floor Python version: PySide6 6.4.3 (the
        # x86_64 floor) requires Python <3.12, so an Intel bundle cannot be
        # built with 3.12 or newer. When the floor module cannot be imported,
        # fall back to accepting any suitably new Python.
        if [[ -n "$want_version" ]]; then
            version="$(run_for "$arch" "$resolved" -c 'import sys;print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)"
            [[ "$version" == "$want_version" ]] || continue
        fi
        printf '%s' "$resolved"
        return 0
    done
    return 1
}


read_version() {
    local arch="$1"
    local python="$2"
    run_for "$arch" "$python" -c \
        'import sys; sys.path.insert(0, "src"); from pdf_studio import __version__; print(__version__)' \
        2>/dev/null || true
}

# --- per-architecture build ----------------------------------------------

# The virtual environment for the host architecture is the shared .venv so
# that the existing developer workflow keeps working. Other architectures get
# their own environment because a virtual environment belongs to exactly one
# architecture.
venv_for() {
    local arch="$1"
    if [[ "$arch" == "$HOST_ARCH" ]]; then
        echo "$ROOT/.venv"
    else
        echo "$ROOT/.venv-macos-$arch"
    fi
}

tesseract_stage_for() {
    local arch="$1"
    if [[ "$arch" == "$HOST_ARCH" ]]; then
        echo "$PACKAGING/tesseract/stage"
    else
        echo "$PACKAGING/tesseract/stage-$arch"
    fi
}

create_venv() {
    local arch="$1"
    local venv="$2"
    local python="$3"

    if [[ -x "$venv/bin/python" ]]; then
        local existing
        existing="$(run_for "$arch" "$venv/bin/python" -c 'import platform;print(platform.machine())' 2>/dev/null || true)"
        # The Python version matters as much as the architecture: the Intel
        # bundle has to be built with Python 3.11, because PySide6 6.4.3 -
        # the last release that still runs on Catalina - does not support
        # Python 3.12. A virtual environment with the wrong interpreter is
        # rebuilt rather than reused.
        local existing_version want_version
        existing_version="$(run_for "$arch" "$venv/bin/python" -c 'import sys;print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)"
        want_version="$(python_version_for_arch "$arch" || true)"
        if [[ "$existing" == "$arch" && ( -z "$want_version" || "$existing_version" == "$want_version" ) ]]; then
            log "Reusing the virtual environment at $venv"
            return 0
        fi
        # Only a directory that is clearly one of the project's own virtual
        # environments is replaced. Anything else is left alone, because the
        # path is derived from the script location.
        case "$(basename "$venv")" in
            .venv|.venv-macos-*)
                if [[ "$existing" != "$arch" ]]; then
                    log "The virtual environment at $venv is for $existing, not $arch; rebuilding it."
                else
                    log "The virtual environment at $venv uses Python $existing_version, not $want_version; rebuilding it."
                fi
                rm -rf "$venv"
                ;;
            *)
                fail "the virtual environment at $venv belongs to $existing, not $arch.
Move it aside and run the build again, or point the build at a different
environment with PDFSTUDIO_PYTHON."
                ;;
        esac
    fi

    log "Creating a $arch virtual environment at $venv"
    run_for "$arch" "$python" -m venv "$venv"
    [[ -x "$venv/bin/python" ]] || fail "the virtual environment was created but $venv/bin/python is missing."
}

install_build_dependencies() {
    local arch="$1"
    local venv="$2"

    log "Installing the build dependencies for $arch"
    run_for "$arch" "$venv/bin/python" -m pip install --upgrade pip setuptools wheel
    # The dependency floor keeps every wheel's deployment target inside the
    # minimum macOS version the bundle claims to support (see
    # packaging/macos/dependency_floor.py). The same requirements generator is
    # verified by packaging/macos/check_dependency_floor.py on Linux in CI,
    # so the floor is checked before the macOS build jobs ever run.
    local requirements_file="$BUILD_ROOT/requirements-$arch.txt"
    mkdir -p "$BUILD_ROOT"
    run_for "$arch" "$venv/bin/python" "$PACKAGING/macos/get_macos_requirements.py" \
        "$arch" > "$requirements_file"
    [[ -s "$requirements_file" ]] || fail \
        "the requirements for $arch are empty; the dependency floor could not be resolved."
    # The project itself is installed with --no-deps: its runtime dependencies
    # are exactly the resolved floor requirements above, so nothing else may
    # be pulled in and lift a wheel's deployment target above the floor.
    run_for "$arch" "$venv/bin/python" -m pip install -r "$requirements_file" pyinstaller
    run_for "$arch" "$venv/bin/python" -m pip install --no-deps -e ".[dev]"
}

build_tesseract_for() {
    local arch="$1"
    local stage="$2"

    if [[ "$SKIP_TESSERACT" == "1" ]]; then
        log "Skipping the Tesseract build (--skip-tesseract)"
        return 0
    fi

    local source
    source="$("$ROOT/packaging/tesseract/fetch_tesseract_source.sh" \
        "$TESSERACT_VERSION" "$ROOT/tesseract-ocr-tesseract-$TESSERACT_VERSION")"

    log "Building the bundled Tesseract for $arch"
    # The static build compiles Leptonica and libtiff from source into a
    # private prefix, so the staged executable needs nothing beyond the
    # system C runtime. That keeps the installer free of external libraries.
    run_for "$arch" "$TESSERACT_SCRIPT" \
        --source "$source" \
        --output "$stage" \
        --static
}

# Copy the native Tesseract tree and the legal documents into the bundle.
stage_bundle_extras() {
    local app="$1"
    local stage="$2"

    if [[ -d "$stage" ]]; then
        log "Staging the bundled Tesseract"
        for target in \
            "$app/Contents/Frameworks/pdf_studio/tesseract" \
            "$app/Contents/Resources/pdf_studio/tesseract"; do
            rm -rf "$target"
            mkdir -p "$target/bin" "$target/share"
            cp -a "$stage/bin/." "$target/bin/"
            cp -a "$stage/share/." "$target/share/"
            if [[ -f "$target/bin/tesseract" ]]; then
                chmod 755 "$target/bin/tesseract"
            else
                echo "[macOS] warning: no Tesseract executable in $stage/bin." >&2
            fi
        done
    else
        # The installer promises its own OCR runtime, and the verification
        # below fails without it, so a missing stage stops the build rather
        # than shipping a bundle that has none.
        fail "the Tesseract stage is missing at $stage; build it with packaging/tesseract/build_tesseract.sh --static, or drop --skip-tesseract."
    fi

    # Apache-2.0, LGPL-3.0 and the BSD licences all require their text to be
    # distributed with the binary, and AGPL-3.0 requires the licence and the
    # source offer to reach every recipient of the object code.
    log "Staging the legal documents"
    local legal_dir="$app/Contents/Resources/legal"
    rm -rf "$legal_dir"
    mkdir -p "$legal_dir"
    local legal_doc
    for legal_doc in LICENSE NOTICE THIRD_PARTY_NOTICES; do
        [[ -f "$ROOT/$legal_doc" ]] && cp -a "$ROOT/$legal_doc" "$legal_dir/"
    done
    for legal_doc in TERMS.md PRIVACY.md LICENSING.md THIRD_PARTY_INVENTORY.md; do
        [[ -f "$ROOT/docs/$legal_doc" ]] && cp -a "$ROOT/docs/$legal_doc" "$legal_dir/"
    done
}

build_native_app() {
    local arch="$1"
    local app_dir="$BUILD_ROOT/$arch"
    local app="$app_dir/$APP_NAME.app"
    local venv
    local python

    python="$(find_python_for "$arch")" || fail \
"no Python $PYTHON_MIN_MINOR+ interpreter for $arch was found.
On an Apple Silicon Mac install an x86_64 Python (the universal2 installer
from python.org works) and make sure Rosetta 2 is installed:
    softwareupdate --install-rosetta"

    venv="$(venv_for "$arch")"
    create_venv "$arch" "$venv" "$python"
    install_build_dependencies "$arch" "$venv"

    local version
    version="$(read_version "$arch" "$venv/bin/python")"
    [[ -n "$version" ]] || fail "could not determine the application version."

    # Set the macOS deployment target for the Tesseract build. This controls
    # the minimum macOS version the bundled Tesseract and its dependencies
    # (Leptonica, libtiff, libjpeg) will load on. Without this they inherit
    # the SDK's target (macOS 15 on current runners) and refuse to start on
    # older systems.
    local deploy_target
    case "$arch" in
        x86_64) deploy_target="${PDFSTUDIO_MACOS_DEPLOYMENT_TARGET_X86_64:-$MACOSX_DEPLOYMENT_TARGET_X86_64}" ;;
        arm64) deploy_target="${PDFSTUDIO_MACOS_DEPLOYMENT_TARGET_ARM64:-$MACOSX_DEPLOYMENT_TARGET_ARM64}" ;;
        *) deploy_target="${MACOSX_DEPLOYMENT_TARGET_X86_64}" ;;
    esac
    export PDFSTUDIO_MACOS_DEPLOYMENT_TARGET="$deploy_target"
    # The Info.plist has to advertise the same minimum. It is written by the
    # PyInstaller spec from this variable, so the bundle cannot claim to
    # support a system it was not built for.
    export PDFSTUDIO_MACOS_MINIMUM_SYSTEM_VERSION="$deploy_target"
    log "macOS deployment target for $arch: $deploy_target"

    build_tesseract_for "$arch" "$(tesseract_stage_for "$arch")"

    log "Generating the brand assets"
    # The brand assets are committed, and a different Pillow version writes
    # different PNG bytes, so the build reuses the committed files.
    run_for "$arch" "$venv/bin/python" "$PACKAGING/build_assets.py" --only-if-changed

    log "Building PDF Studio for $arch"
    rm -rf "$ROOT/build/pdfstudio" "$app_dir" "$ROOT/dist/$APP_NAME.app"
    mkdir -p "$app_dir"
    # The distpath keeps the per-architecture bundles apart, so an Intel
    # build and an Apple Silicon build never overwrite each other.
    run_for "$arch" "$venv/bin/python" -m PyInstaller \
        --noconfirm --clean \
        --distpath "$app_dir" \
        "$PACKAGING/pdfstudio.spec"

    # Some PyInstaller versions place the bundle in the default distpath
    # regardless, so move it into place when that happens.
    if [[ ! -d "$app" && -d "$ROOT/dist/$APP_NAME.app" ]]; then
        mv "$ROOT/dist/$APP_NAME.app" "$app"
    fi
    [[ -d "$app" ]] || fail "PyInstaller did not produce $app"

    # The one-folder output of the COLLECT step is not part of the macOS
    # bundle and would only confuse the Linux and Windows layouts.
    rm -rf "$app_dir/pdfstudio" "$ROOT/dist/pdfstudio"

    stage_bundle_extras "$app" "$(tesseract_stage_for "$arch")"
    thin_bundle_to_arch "$app" "$arch"
    sign_app "$app"

    BUILT_APP_PATH="$app"
}

# --- architecture thinning --------------------------------------------------

thin_bundle_to_arch() {
    local app="$1"
    local arch="$2"

    log "Reducing the bundle to $arch"

    # The Python wheels are universal2 binaries that carry an x86_64 slice and
    # an arm64 slice. The two slices do not have the same deployment target:
    # PySide6 6.4.3 ships an x86_64 slice that runs on macOS 10.14 next to
    # an arm64 slice that needs macOS 11.0, because no Apple Silicon Mac
    # ever ran an older system.
    #
    # Leaving the other architecture in the bundle has two consequences. The
    # bundle is twice as large as it needs to be, and a bundle that claims
    # to support macOS 10.15 contains a file that needs macOS 11.0, which
    # is exactly the kind of mismatch that makes an installer fail on the
    # system it promises to support.
    #
    # lipo removes the slices that do not belong to the architecture being
    # built, so the bundle really contains only what the target system runs.
    command -v lipo >/dev/null 2>&1 || fail "the lipo command is missing."

    local file
    local count=0
    while IFS= read -r -d '' file; do
        # A file that is not a Mach-O binary has no slices and lipo refuses
        # it; the magic number tells the two apart.
        local magic
        magic="$(LC_ALL=C head -c 4 "$file" | od -An -tx1 | tr -d ' \n')"
        case "$magic" in
            cffaedfe|cefaedfe|cafebabe|bebafeca) ;;
            *) continue ;;
        esac

        # A thin binary that is already the right architecture is left alone.
        local arches
        arches="$(lipo -archs "$file" 2>/dev/null || true)"
        [[ -n "$arches" ]] || continue
        if [[ "$arches" == "$arch" ]]; then
            continue
        fi
        if [[ "$arches" != *"$arch"* ]]; then
            fail "$file has no $arch slice (it has: $arches)"
        fi

        lipo -thin "$arch" -output "$file.thin" "$file"
        mv "$file.thin" "$file"
        count=$((count + 1))
    done < <(find "$app" -type f -print0)

    log "Thinned $count file(s) to $arch"
}

# --- signing --------------------------------------------------------------

sign_app() {
    local app="$1"
    local identity="${PDFSTUDIO_CODESIGN_IDENTITY:-}"

    if [[ -n "$identity" ]]; then
        log "Signing the application bundle"
        codesign --force --deep --options runtime --timestamp --sign "$identity" "$app"
        codesign --verify --deep --strict --verbose=2 "$app"
    else
        echo "[macOS] warning: PDFSTUDIO_CODESIGN_IDENTITY is unset; using ad-hoc signing." >&2
        codesign --force --deep --sign - "$app" >/dev/null
    fi
}

sign_installer() {
    local pkg="$1"
    local identity="${PDFSTUDIO_INSTALLER_IDENTITY:-}"
    [[ -n "$identity" ]] || return 0
    log "Signing the installer package"
    productsign --sign "$identity" "$pkg" "$pkg.signed"
    mv "$pkg.signed" "$pkg"
}

notarize() {
    local artifact="$1"
    local profile="${PDFSTUDIO_NOTARY_PROFILE:-}"

    [[ -n "$profile" ]] || return 0
    [[ "$NOTARIZE" == "1" ]] || return 0
    if [[ -z "${PDFSTUDIO_CODESIGN_IDENTITY:-}" ]]; then
        echo "[macOS] warning: notarization needs PDFSTUDIO_CODESIGN_IDENTITY; skipping." >&2
        return 0
    fi

    log "Submitting $(basename "$artifact") for notarization"
    xcrun notarytool submit "$artifact" --keychain-profile "$profile" --wait
    xcrun stapler staple "$artifact"
}

# --- packaging ------------------------------------------------------------

arch_label() {
    case "$1" in
        x86_64) echo "x64" ;;
        arm64) echo "arm64" ;;
        universal2) echo "universal2" ;;
        *) echo "$1" ;;
    esac
}

package_app() {
    local arch="$1"
    local app="$2"
    local label
    label="$(arch_label "$arch")"
    local version="$3"

    local dmg="$DIST/pdfstudio_${version}_${label}.dmg"
    local pkg="$DIST/pdfstudio_${version}_${label}.pkg"
    local stage="$BUILD_ROOT/dmg-$label"
    local work="$BUILD_ROOT/pkg-$label"
    local component="$work/component.pkg"

    mkdir -p "$DIST"

    log "Building the $label disk image"
    rm -rf "$stage" "$dmg"
    mkdir -p "$stage"
    ditto "$app" "$stage/$APP_NAME.app"
    ln -s /Applications "$stage/Applications"
    hdiutil create \
        -volname "$APP_NAME" \
        -srcfolder "$stage" \
        -ov -format UDZO \
        "$dmg" >/dev/null

    log "Building the $label installer package"
    rm -rf "$work" "$pkg"
    mkdir -p "$work/resources"
    pkgbuild \
        --component "$app" \
        --install-location "/Applications" \
        --identifier "$BUNDLE_ID" \
        --version "$version" \
        "$component" >/dev/null

    # A distribution file turns the package into a real installer window with
    # a title, a welcome message and a summary. The component package has to
    # sit next to the distribution file because the distribution refers to it
    # by relative name.
    cp "$PACKAGING/macos/welcome.html" "$PACKAGING/macos/conclusion.html" "$work/resources/"
    sed "s/__VERSION__/$version/g" "$PACKAGING/macos/Distribution.xml" > "$work/distribution.xml"

    if ! (cd "$work" && productbuild \
        --package component.pkg \
        --distribution distribution.xml \
        --resources resources \
        --identifier "$BUNDLE_ID" \
        --version "$version" \
        "$pkg" >/dev/null); then
        # A distribution file needs the component package to be inside the
        # working directory, so fall back to a plain package when the rich
        # installer cannot be produced.
        log "Falling back to a plain installer package"
        productbuild --package "$component" "$pkg" >/dev/null
    fi

    sign_installer "$pkg"
    notarize "$dmg"
    notarize "$pkg"

    echo "$dmg"
    echo "$pkg"
}

# --- verification ---------------------------------------------------------

verify_app() {
    local app="$1"
    local arch="$2"
    [[ "$SKIP_VERIFY" == "1" ]] && return 0
    local python
    python="$(command -v python3 || true)"
    [[ -n "$python" ]] || { echo "[macOS] warning: python3 is unavailable; skipping verification." >&2; return 0; }
    log "Verifying that the $arch bundle is self-contained"
    "$python" "$VERIFY_TOOL" "$app" --smoke-test --expect-arch "$arch" \
        --require-tesseract
}

# --- universal2 -----------------------------------------------------------

merge_universal2() {
    local intel_app="$BUILD_ROOT/x86_64/$APP_NAME.app"
    local arm64_app="$BUILD_ROOT/arm64/$APP_NAME.app"
    local output="$BUILD_ROOT/universal2/$APP_NAME.app"

    [[ -d "$intel_app" ]] || fail "the Intel build is missing at $intel_app"
    [[ -d "$arm64_app" ]] || fail "the Apple Silicon build is missing at $arm64_app"

    log "Merging the Intel and Apple Silicon builds into a universal2 bundle"
    rm -rf "$BUILD_ROOT/universal2"
    mkdir -p "$BUILD_ROOT/universal2"
    python3 "$MERGE_TOOL" --intel "$intel_app" --arm64 "$arm64_app" --output "$output"
    sign_app "$output"
}

# --- driver ---------------------------------------------------------------

build_arch_list() {
    local list="$1"
    local arch
    local parts
    local result=()
    IFS=',' read -ra parts <<< "$list"
    for arch in ${parts[@]+"${parts[@]}"}; do
        arch="${arch// /}"
        [[ -n "$arch" ]] || continue
        case "$arch" in
            host) result+=("$HOST_ARCH") ;;
            x86_64|arm64|universal2) result+=("$arch") ;;
            *)
                fail "unknown architecture '$arch'; use host, x86_64, arm64 or universal2"
                ;;
        esac
    done
    printf '%s\n' ${result[@]+"${result[@]}"}
}

# macOS ships bash 3.2, which has no mapfile, so the list is read with a
# while loop instead.
REQUESTED=()
while IFS= read -r arch; do
    [[ -n "$arch" ]] && REQUESTED+=("$arch")
done < <(build_arch_list "$ARCHS")
[[ "${#REQUESTED[@]}" -gt 0 ]] || fail "no architecture was requested."

NEEDS_X86=0
NEEDS_ARM=0
NEEDS_UNIVERSAL=0
for arch in "${REQUESTED[@]}"; do
    case "$arch" in
        x86_64) NEEDS_X86=1 ;;
        arm64) NEEDS_ARM=1 ;;
        universal2) NEEDS_UNIVERSAL=1 ;;
    esac
done

log "Host architecture: $HOST_ARCH"
log "Requested: ${REQUESTED[*]}"

# The host build always happens first because it supplies the version number.
HOST_PYTHON="$(find_python_for "$HOST_ARCH")" || fail "no usable Python was found for $HOST_ARCH."
HOST_VENV="$(venv_for "$HOST_ARCH")"
create_venv "$HOST_ARCH" "$HOST_VENV" "$HOST_PYTHON"
VERSION="$(read_version "$HOST_ARCH" "$HOST_VENV/bin/python")"
[[ -n "$VERSION" ]] || fail "could not determine the application version."
log "PDF Studio $VERSION"

BUILT_APPS=()

build_and_package() {
    local arch="$1"
    local app
    build_native_app "$arch"
    app="$BUILT_APP_PATH"
    verify_app "$app" "$arch"
    package_app "$arch" "$app" "$VERSION"
    BUILT_APPS+=("$arch")
}

for arch in "${REQUESTED[@]}"; do
    if [[ "$arch" == "universal2" ]]; then
        continue
    fi
    build_and_package "$arch"
done

if [[ "$NEEDS_UNIVERSAL" == "1" ]]; then
    # Build whichever native architecture is still missing. On an Intel Mac
    # the Apple Silicon bundle cannot be produced, so universal2 is not
    # possible and the script says so instead of shipping a broken bundle.
    if [[ "$NEEDS_X86" != "1" && ! -d "$BUILD_ROOT/x86_64/$APP_NAME.app" ]]; then
        build_and_package x86_64
    fi
    if [[ "$NEEDS_ARM" != "1" && ! -d "$BUILD_ROOT/arm64/$APP_NAME.app" ]]; then
        if [[ "$HOST_ARCH" != "arm64" ]]; then
            fail "a universal2 bundle needs an Apple Silicon build, which cannot be produced on an Intel Mac."
        fi
        build_and_package arm64
    fi
    merge_universal2
    verify_app "$BUILD_ROOT/universal2/$APP_NAME.app" universal2
    package_app universal2 "$BUILD_ROOT/universal2/$APP_NAME.app" "$VERSION"
    BUILT_APPS+=("universal2")
fi

# The unversioned aliases point at the host build, matching the Linux and
# Windows distributions where pdfstudio.deb and pdfstudio.msi are the
# primary download names. When only a universal2 build was produced, the
# alias points at that one.
PRIMARY=""
for arch in ${BUILT_APPS[@]+"${BUILT_APPS[@]}"}; do
    if [[ "$arch" == "$HOST_ARCH" ]]; then
        PRIMARY="$arch"
        break
    fi
done
if [[ -z "$PRIMARY" ]]; then
    for arch in ${BUILT_APPS[@]+"${BUILT_APPS[@]}"}; do
        PRIMARY="$arch"
        break
    done
fi

if [[ -n "$PRIMARY" ]]; then
    for extension in dmg pkg; do
        artifact="$DIST/pdfstudio_${VERSION}_$(arch_label "$PRIMARY").$extension"
        if [[ -f "$artifact" ]]; then
            cp -f "$artifact" "$DIST/pdfstudio.$extension"
        fi
    done
fi

"$HOST_VENV/bin/python" "$PACKAGING/write_checksums.py"

log "Finished. Installers are in $DIST:"
for artifact in "$DIST"/pdfstudio_*.dmg "$DIST"/pdfstudio_*.pkg; do
    [[ -f "$artifact" ]] && echo "  $(basename "$artifact")"
done
