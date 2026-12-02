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

# Build Tesseract 5.5.1 and stage a portable runtime for PDF Studio.
#
# Two build strategies are supported:
#
#   --static   Build Leptonica (and, when needed, libtiff) from source into a
#              private prefix and link Tesseract against it. The resulting
#              binary is self-contained: on Linux it needs nothing beyond
#              libc/libm, so it can be dropped into an installer as a single
#              file. This is the recommended path.
#
#   (default)  Use the Leptonica installed by the operating system and bundle
#              the resulting shared libraries next to the executable.
#
# On Linux, --no-root avoids any privileged package installation: the missing
# development headers are fetched with "apt-get download" and unpacked into a
# private sysroot, and every dependency is compiled from source.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd -P)"
OUTPUT_DIR="$SCRIPT_DIR/stage"
SOURCE_DIR="$REPO_ROOT/tesseract-ocr-tesseract-0995615"
TESSDATA_BEST_DIR="${TESSDATA_BEST_DIR:-}"
BUILD_JOBS="${BUILD_JOBS:-}"
SKIP_DEPENDENCY_INSTALL="${TESSERACT_SKIP_DEPENDENCY_INSTALL:-0}"

LEPTONICA_VERSION="1.83.1"
TIFF_VERSION="4.7.0"
LIBJPEG_VERSION="3.0.4"
ZLIB_VERSION="1.3.1"
LIBPNG_VERSION="1.6.44"

# macOS deployment target. Defaults to 10.15 (Catalina) for x86_64 compatibility.
# Can be overridden with PDFSTUDIO_MACOS_DEPLOYMENT_TARGET environment variable.
MACOSX_DEPLOYMENT_TARGET="${PDFSTUDIO_MACOS_DEPLOYMENT_TARGET:-10.15}"

# Build zlib and libpng from source even where the operating system provides
# a static archive. macOS always takes this path, because the archive of a
# Homebrew formula is built for the current macOS release and would drag the
# bundle's minimum system version up with it. The variable exists so that the
# same code path can be exercised on Linux.
FORCE_SOURCE_LIBS="${PDFSTUDIO_FORCE_SOURCE_LIBS:-0}"

LEPTONICA_URL="https://github.com/DanBloomberg/leptonica/releases/download/${LEPTONICA_VERSION}/leptonica-${LEPTONICA_VERSION}.tar.gz"
TIFF_URL="https://download.osgeo.org/libtiff/tiff-${TIFF_VERSION}.tar.gz"
LIBJPEG_URL="https://github.com/libjpeg-turbo/libjpeg-turbo/releases/download/${LIBJPEG_VERSION}/libjpeg-turbo-${LIBJPEG_VERSION}.tar.gz"
ZLIB_URL="https://zlib.net/fossils/zlib-${ZLIB_VERSION}.tar.gz"
LIBPNG_URL="https://download.sourceforge.net/libpng/libpng16/${LIBPNG_VERSION}/libpng-${LIBPNG_VERSION}.tar.gz"
TRAINEDDATA_URL="https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata"

USE_STATIC=0
NO_ROOT=0
OUTPUT_SET=0
SOURCE_SET=0

usage() {
    cat <<'EOF'
Usage: build_tesseract.sh [--output DIR] [--source DIR] [--tessdata-best DIR]
                          [--static] [--no-root]

Build Tesseract 5.5.1 from source and stage this layout:

  <output>/bin/tesseract
  <output>/share/tessdata/eng.traineddata

Options:
  --output DIR          Staging directory (default: packaging/tesseract/stage).
  --source DIR          Extracted Tesseract 5.5.1 source tree (default:
                        ../../tesseract-ocr-tesseract-0995615).
  --tessdata-best DIR   Optional directory of *.traineddata files to copy to
                        <output>/share/tessdata_best.
  --static              Build Leptonica and libtiff from source into a private
                        prefix and link Tesseract against them. The staged
                        binary is self-contained and needs no RPATH fixes.
  --no-root             Never use sudo or a privileged package manager. On
                        Linux the missing development headers are downloaded
                        with "apt-get download" and unpacked locally.
  -h, --help            Show this help.

Environment variables:
  BUILD_JOBS                         Parallel build jobs (default: CPU count).
  TESSERACT_SKIP_DEPENDENCY_INSTALL  Set to 1 to skip apt/brew installation.
  TESSDATA_BEST_DIR                  Default for --tessdata-best.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --output)
            [[ $# -ge 2 ]] || { echo "error: --output requires a directory" >&2; exit 2; }
            OUTPUT_DIR="$2"
            OUTPUT_SET=1
            shift 2
            ;;
        --output=*)
            OUTPUT_DIR="${1#*=}"
            OUTPUT_SET=1
            shift
            ;;
        --source)
            [[ $# -ge 2 ]] || { echo "error: --source requires a directory" >&2; exit 2; }
            SOURCE_DIR="$2"
            SOURCE_SET=1
            shift 2
            ;;
        --source=*)
            SOURCE_DIR="${1#*=}"
            SOURCE_SET=1
            shift
            ;;
        --tessdata-best)
            [[ $# -ge 2 ]] || { echo "error: --tessdata-best requires a directory" >&2; exit 2; }
            TESSDATA_BEST_DIR="$2"
            shift 2
            ;;
        --tessdata-best=*)
            TESSDATA_BEST_DIR="${1#*=}"
            shift
            ;;
        --static)
            USE_STATIC=1
            shift
            ;;
        --no-root)
            NO_ROOT=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            break
            ;;
        -*)
            echo "error: unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
        *)
            if [[ "$OUTPUT_SET" -eq 0 ]]; then
                OUTPUT_DIR="$1"
                OUTPUT_SET=1
            elif [[ "$SOURCE_SET" -eq 0 ]]; then
                SOURCE_DIR="$2"
                SOURCE_SET=1
            else
                echo "error: unexpected argument: $1" >&2
                usage >&2
                exit 2
            fi
            shift
            ;;
    esac
done

if [[ $# -gt 0 ]]; then
    echo "error: unexpected argument: $1" >&2
    exit 2
fi

if [[ ! -d "$SOURCE_DIR" ]]; then
    echo "error: Tesseract source directory not found: $SOURCE_DIR" >&2
    echo "Pass --source or extract the 5.5.1 source into the repository." >&2
    exit 1
fi
if [[ ! -f "$SOURCE_DIR/VERSION" || ! -f "$SOURCE_DIR/CMakeLists.txt" ]]; then
    echo "error: source directory is not a Tesseract source tree: $SOURCE_DIR" >&2
    exit 1
fi

SOURCE_VERSION="$(tr -d '[:space:]' < "$SOURCE_DIR/VERSION")"
if [[ "$SOURCE_VERSION" != "5.5.1" ]]; then
    echo "error: expected Tesseract 5.5.1, found $SOURCE_VERSION in $SOURCE_DIR/VERSION" >&2
    exit 1
fi

SOURCE_DIR="$(cd "$SOURCE_DIR" && pwd -P)"
mkdir -p "$OUTPUT_DIR"
OUTPUT_DIR="$(cd "$OUTPUT_DIR" && pwd -P)"
if [[ "$OUTPUT_DIR" == "/" ]]; then
    echo "error: refusing to use / as the staging directory" >&2
    exit 1
fi

if [[ -z "$BUILD_JOBS" ]]; then
    if command -v nproc >/dev/null 2>&1; then
        BUILD_JOBS="$(nproc)"
    elif command -v sysctl >/dev/null 2>&1; then
        BUILD_JOBS="$(sysctl -n hw.ncpu)"
    else
        BUILD_JOBS=1
    fi
fi

BUILD_ROOT="$REPO_ROOT/build/tesseract/5.5.1"
INSTALL_ROOT="$BUILD_ROOT/install"
PREFIX="$BUILD_ROOT/prefix"
DOWNLOAD_DIR="$BUILD_ROOT/downloads"

log() { printf '\n==> %s\n' "$*"; }

fail() {
    echo "error: $*" >&2
    exit 1
}

have() { command -v "$1" >/dev/null 2>&1; }

download() {
    local url="$1" destination="$2"
    if [[ -s "$destination" ]]; then
        return 0
    fi
    mkdir -p "$(dirname "$destination")"
    if have curl; then
        curl --fail --location --retry 3 --output "$destination" "$url"
    elif have wget; then
        wget -O "$destination" "$url"
    else
        fail "curl or wget is required to download $url"
    fi
}

install_dependencies() {
    if [[ "$SKIP_DEPENDENCY_INSTALL" == "1" ]]; then
        log "Skipping dependency installation (TESSERACT_SKIP_DEPENDENCY_INSTALL=1)"
        return
    fi
    if [[ "$NO_ROOT" == "1" ]]; then
        log "Skipping privileged dependency installation (--no-root)"
        return
    fi

    if have apt-get; then
        local sudo_cmd=""
        if [[ "$(id -u)" -ne 0 ]]; then
            have sudo || fail "apt-get is available but sudo is not"
            sudo_cmd="sudo"
        fi
        log "Installing Linux build dependencies with apt-get"
        $sudo_cmd apt-get update
        $sudo_cmd apt-get install -y \
            autoconf automake build-essential ca-certificates cmake \
            curl libarchive-dev libicu-dev libjpeg-dev libjpeg-turbo8-dev \
            libleptonica-dev libpng-dev libtiff-dev libtool ninja-build \
            pkg-config zlib1g-dev
    elif have brew; then
        if [[ "$USE_STATIC" == "1" ]]; then
            # The static macOS build compiles every dependency from source
            # into a private prefix, with the deployment target of the
            # bundle. No library formula is used: a Homebrew library is
            # built for the current macOS release, and linking against one
            # raises the minimum system version of the whole installer to
            # macOS 15. That is exactly how the published v0.1.0 bundle
            # ended up with a libzstd that refused to start on anything
            # older than macOS 15.
            #
            # Only the tools that build the source are installed. They are
            # programs that run on the build machine and are never part of
            # the bundle, so their version does not matter.
            #
            # The runner image already carries all of them, so the package
            # manager is only asked for the ones that are really missing.
            # A build that depends on a download it does not need is a
            # build that fails when the network is slow.
            #
            # The check and the formula do not always have the same name.
            # macOS ships a program called "libtool" that is not the GNU
            # libtool, so its presence says nothing about the build; the
            # command the autotools build actually runs is "libtoolize",
            # and it lives in the formula "libtool".
            local missing_formulas=()
            have autoconf || missing_formulas+=(autoconf)
            have automake || missing_formulas+=(automake)
            have libtoolize || missing_formulas+=(libtool)
            have pkg-config || missing_formulas+=(pkg-config)
            if [[ ${#missing_formulas[@]} -gt 0 ]]; then
                log "Installing the macOS build tools with Homebrew: ${missing_formulas[*]}"
                brew install "${missing_formulas[@]}"
            else
                log "The macOS build tools are already installed"
            fi

            # Homebrew installs the commands of its libtool under a "g"
            # prefix on macOS, because the system already has a program with
            # the same name, and it only offers the normal names in a
            # directory that is not on the path. The autotools build looks
            # for "libtoolize" there, so that directory has to be added.
            local gnubin
            gnubin="$(brew --prefix libtool 2>/dev/null || true)/libexec/gnubin"
            if [[ -d "$gnubin" ]]; then
                case ":$PATH:" in
                    *":$gnubin:"*) ;;
                    *)
                        PATH="$gnubin:$PATH"
                        export PATH
                        ;;
                esac
            fi
            return
        fi
        log "Installing macOS build dependencies with Homebrew"
        # Leptonica is installed here as well as in the private prefix used by
        # the static build: the dynamic build links against it directly.
        brew install autoconf automake cmake icu4c leptonica libarchive \
            libjpeg-turbo libpng libtool libtiff pkg-config zlib
    else
        fail "supported package manager not found (expected apt-get or brew)"
    fi
}

# ---------------------------------------------------------------------------
# No-root Linux support: fetch development headers without any privileges.
# ---------------------------------------------------------------------------

SYSROOT="$BUILD_ROOT/sysroot"

fetch_linux_headers() {
    log "Fetching development headers without root (apt-get download)"
    have apt-get || fail "--no-root on Linux needs apt-get"
    have dpkg-deb || fail "--no-root on Linux needs dpkg-deb"

    mkdir -p "$DOWNLOAD_DIR/debs" "$SYSROOT"
    (
        cd "$DOWNLOAD_DIR/debs"
        apt-get download \
            libtiff-dev \
            libjpeg-turbo8-dev \
            libjpeg-dev \
            libpng-dev \
            zlib1g-dev
    ) || fail "could not download the development packages"

    for package in "$DOWNLOAD_DIR"/debs/*.deb; do
        [[ -f "$package" ]] || continue
        dpkg-deb -x "$package" "$SYSROOT"
    done

    # Debian and Ubuntu keep the architecture-specific headers in their own
    # directory; move them up one level so a single -I covers everything.
    local arch_dir
    arch_dir="$(find "$SYSROOT/usr/include" -maxdepth 1 -type d -name '*-linux-gnu' | head -n 1 || true)"
    if [[ -n "$arch_dir" ]]; then
        cp -a "$arch_dir"/. "$SYSROOT/usr/include/"
    fi

    # Collect the static archives that ship with the development packages.
    local lib_dir="$SYSROOT/usr/lib/x86_64-linux-gnu"
    [[ -d "$lib_dir" ]] || lib_dir="$(find "$SYSROOT/usr/lib" -maxdepth 1 -type d -name '*-linux-gnu' | head -n 1 || true)"
    if [[ -n "$lib_dir" && -d "$lib_dir" ]]; then
        mkdir -p "$SYSROOT/lib"
        cp -a "$lib_dir"/. "$SYSROOT/lib/" 2>/dev/null || true
    fi

    [[ -f "$SYSROOT/usr/include/zlib.h" ]] || fail "zlib.h was not found in the downloaded packages"
    [[ -f "$SYSROOT/usr/include/jpeglib.h" ]] || fail "jpeglib.h was not found in the downloaded packages"
    [[ -f "$SYSROOT/usr/include/png.h" ]] || fail "png.h was not found in the downloaded packages"
    [[ -f "$SYSROOT/usr/include/tiffio.h" ]] || fail "tiffio.h was not found in the downloaded packages"
}

# Copy the downloaded headers, static archives and pkg-config files into the
# private prefix. libtiff is deliberately excluded: this script builds its own
# libtiff, and the distribution archive must not shadow it.
stage_sysroot() {
    log "Staging the downloaded headers and archives into the private prefix"
    mkdir -p "$PREFIX/include" "$PREFIX/lib" "$PREFIX/lib/pkgconfig"

    if [[ -d "$SYSROOT/usr/include" ]]; then
        cp -a "$SYSROOT/usr/include/." "$PREFIX/include/"
    fi

    local lib_dir
    lib_dir="$(find "$SYSROOT" -maxdepth 3 -type d -name '*-linux-gnu' -path '*/lib/*' | head -n 1 || true)"
    if [[ -z "$lib_dir" ]]; then
        lib_dir="$(find "$SYSROOT" -maxdepth 3 -type d -name '*-linux-gnu' | head -n 1 || true)"
    fi
    if [[ -n "$lib_dir" && -d "$lib_dir" ]]; then
        local archive
        for archive in "$lib_dir"/libjpeg.a "$lib_dir"/libpng16.a "$lib_dir"/libz.a; do
            [[ -f "$archive" ]] || continue
            cp -f "$archive" "$PREFIX/lib/"
        done
    fi

    local pc_dir
    pc_dir="$(find "$SYSROOT" -maxdepth 4 -type d -name pkgconfig | head -n 1 || true)"
    if [[ -n "$pc_dir" && -d "$pc_dir" ]]; then
        local pc_file
        for pc_file in "$pc_dir"/*.pc; do
            [[ -f "$pc_file" ]] || continue
            # Keep our own libtiff package description.
            [[ "$(basename "$pc_file")" == "libtiff-4.pc" ]] && continue
            cp -f "$pc_file" "$PREFIX/lib/pkgconfig/"
        done
    fi
}

# ---------------------------------------------------------------------------
# Static build: Leptonica + libtiff + Tesseract in a private prefix.
# ---------------------------------------------------------------------------

write_leptonica_cmake_config() {
    local cmake_dir="$PREFIX/lib/cmake/Leptonica"
    mkdir -p "$cmake_dir"

    # The link closure is published as one ordered list: the Leptonica archive
    # has to come before the archives it depends on. Tesseract uses this list
    # both for its own link and for the TIFF support probe, so the probe
    # resolves the same way the real build does.
    local closure="$PREFIX/lib/libleptonica.a"
    local name
    for name in tiff jpeg png16 z; do
        if [[ -f "$PREFIX/lib/lib${name}.a" ]]; then
            closure="$closure;$PREFIX/lib/lib${name}.a"
        fi
    done
    closure="$closure;-lm"

    cat > "$cmake_dir/LeptonicaConfig.cmake" <<EOF
# Generated by packaging/tesseract/build_tesseract.sh.
#
# The autotools build of Leptonica does not produce LeptonicaTargets.cmake,
# so this config publishes plain variables instead of imported targets.

set(Leptonica_VERSION "${LEPTONICA_VERSION}")
set(Leptonica_VERSION_MAJOR 1)
set(Leptonica_VERSION_MINOR 83)
set(Leptonica_VERSION_PATCH 1)

get_filename_component(_lept_prefix "\${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)

set(Leptonica_INCLUDE_DIRS "\${_lept_prefix}/include/leptonica")
set(Leptonica_LIBRARY_DIRS "\${_lept_prefix}/lib")

# Tesseract's CONFIG branch does not call link_directories(), so absolute
# archive paths are used. The list carries Leptonica's private dependencies
# in link order.
set(Leptonica_LIBRARIES "${closure}")

# Full static link closure for Leptonica ${LEPTONICA_VERSION}.
set(Leptonica_STATIC_LIBRARIES
    leptonica
    tiff
    jpeg
    png16
    z
    m)

unset(_lept_prefix)
EOF

    cat > "$cmake_dir/LeptonicaConfig-version.cmake" <<EOF
set(PACKAGE_VERSION "${LEPTONICA_VERSION}")

if(PACKAGE_FIND_VERSION VERSION_EQUAL PACKAGE_VERSION)
  set(PACKAGE_VERSION_EXACT True)
  set(PACKAGE_VERSION_COMPATIBLE True)
elseif(PACKAGE_FIND_VERSION VERSION_LESS PACKAGE_VERSION)
  set(PACKAGE_VERSION_COMPATIBLE True)
endif()
EOF
}

write_leptonica_pkgconfig() {
    mkdir -p "$PREFIX/lib/pkgconfig"
    cat > "$PREFIX/lib/pkgconfig/lept.pc" <<EOF
prefix=$PREFIX
exec_prefix=\${prefix}
libdir=\${exec_prefix}/lib
includedir=\${prefix}/include/leptonica

Name: leptonica
Description: An open source C library for efficient image processing and image analysis operations
Version: ${LEPTONICA_VERSION}
Libs: -L\${libdir} -lleptonica
Libs.private: -ltiff -ljpeg -lpng16 -lz -lm
Cflags: -I\${includedir}
EOF
}

# Look for a static archive in the usual system and Homebrew locations and
# copy it into the private prefix.
#
# The multi-architecture directory is written as "/usr/lib"/*/... on purpose:
# a fully quoted pattern is never expanded by the shell, so the literal name
# would be tested and never found. The static archives live in
# /usr/lib/x86_64-linux-gnu on Debian and Ubuntu, and this is the only place
# they are looked for.
stage_static_archive() {
    local name="$1"
    local target="$PREFIX/lib/lib${name}.a"
    [[ -f "$target" ]] && return 0

    local candidate
    for candidate in \
        "/usr/lib"/*/"lib${name}.a" \
        "/usr/lib/lib${name}.a" \
        "/usr/local/lib/lib${name}.a" \
        /opt/homebrew/opt/*/lib/"lib${name}.a" \
        /usr/local/opt/*/lib/"lib${name}.a"; do
        [[ -f "$candidate" ]] || continue
        cp -f "$candidate" "$target"
        return 0
    done
    return 1
}

# Copy the matching headers into the private prefix when they are missing.
stage_system_header() {
    local header="$1"
    local target="$PREFIX/include/$header"
    [[ -f "$target" ]] && return 0

    local candidate
    for candidate in \
        "/usr/include/$header" \
        "/usr/local/include/$header" \
        "/usr/include"/*/"$header" \
        "/usr/local/include"/*/"$header" \
        "/opt/homebrew/opt"/*/"include/$header" \
        "/usr/local/opt"/*/"include/$header"; do
        [[ -f "$candidate" ]] || continue
        cp -f "$candidate" "$target"
        return 0
    done
    return 1
}

# Check that the private prefix really contains a usable libjpeg: the archive
# and every header that libtiff and Leptonica include by name. libtiff's
# tif_jpeg.c includes "jerror.h", which is not part of the usual set of
# public headers that a package manager installs, so a prefix that only has
# the archive and jpeglib.h fails much later with a compiler error that does
# not say where the header was looked for.
#
# The archive is required on every platform: without it there is nothing to
# link against. The headers are only strictly required where we build libjpeg
# ourselves, because there is no system copy to fall back on. On Linux the
# compiler's own include path already holds them, so a header that could not
# be staged is reported as a warning.
verify_jpeg_prefix() {
    [[ -f "$PREFIX/lib/libjpeg.a" ]] ||
        fail "libjpeg.a is missing from $PREFIX/lib"

    local header
    for header in jpeglib.h jconfig.h jmorecfg.h jerror.h; do
        if [[ -f "$PREFIX/include/$header" ]]; then
            continue
        fi
        if [[ "$(uname -s)" == "Darwin" ]]; then
            fail "the JPEG include directory $PREFIX/include is missing $header"
        fi
        log "warning: $header was not staged into $PREFIX/include"
    done
}

# Build libjpeg-turbo into the private prefix.
#
# macOS has no system libjpeg, and the Homebrew build of it is not guaranteed
# to be the build the rest of the prefix was compiled against. Building it
# here keeps the archive and the headers together, which is what libtiff and
# Leptonica need: both include the headers by name, so a prefix with the
# archive but without the headers does not compile.
build_libjpeg() {
    log "Building libjpeg-turbo ${LIBJPEG_VERSION} (static)"
    local tarball="$DOWNLOAD_DIR/libjpeg-turbo-${LIBJPEG_VERSION}.tar.gz"
    local source_dir="$BUILD_ROOT/libjpeg-turbo-${LIBJPEG_VERSION}"

    download "$LIBJPEG_URL" "$tarball"
    rm -rf "$source_dir" "$BUILD_ROOT/jpeg-build"
    tar xzf "$tarball" -C "$BUILD_ROOT"

    local extra_args=()
    if [[ "$(uname -m)" == "x86_64" ]]; then
        # The 64-bit SIMD sources are assembled with nasm, which the macOS
        # runners do not ship. The portable C code is used instead.
        extra_args=(-DWITH_SIMD=OFF)
    fi

    local macos_deploy_args=()
    if [[ "$(uname -s)" == "Darwin" ]]; then
        macos_deploy_args=(-DCMAKE_OSX_DEPLOYMENT_TARGET="$MACOSX_DEPLOYMENT_TARGET")
    fi

    cmake -S "$source_dir" -B "$BUILD_ROOT/jpeg-build" \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$PREFIX" \
        -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
        -DENABLE_SHARED=OFF \
        -DENABLE_STATIC=ON \
        -DWITH_TURBOJPEG=OFF \
        -DWITH_FUZZ=OFF \
        ${extra_args[@]+"${extra_args[@]}"} \
        ${macos_deploy_args[@]+"${macos_deploy_args[@]}"}
    cmake --build "$BUILD_ROOT/jpeg-build" --parallel "$BUILD_JOBS"
    cmake --install "$BUILD_ROOT/jpeg-build"

    verify_jpeg_prefix
    log "libjpeg-turbo ${LIBJPEG_VERSION} built"
}

build_libtiff() {
    log "Building libtiff ${TIFF_VERSION} (static, JPEG + zlib only)"
    local tarball="$DOWNLOAD_DIR/tiff-${TIFF_VERSION}.tar.gz"
    local source_dir="$BUILD_ROOT/tiff-${TIFF_VERSION}"

    download "$TIFF_URL" "$tarball"
    rm -rf "$source_dir" "$BUILD_ROOT/tiff-build"
    tar xzf "$tarball" -C "$BUILD_ROOT"

    if [[ "$(uname -s)" == "Darwin" ]]; then
        # macOS has no system libjpeg, so the library is built from source
        # into the same prefix as the rest of the static build.
        build_libjpeg
    else
        stage_static_archive jpeg || fail "libjpeg.a is required to build libtiff statically"
        # libtiff includes the internal libjpeg headers by name, so all of them
        # have to be in the prefix: "jerror.h" is included by tif_jpeg.c. The
        # development package puts them in /usr/include, which is searched by
        # default, but they are staged here as well so that the compile uses
        # the same copy of the library as the link does.
        stage_system_header jpeglib.h || true
        stage_system_header jconfig.h || true
        stage_system_header jmorecfg.h || true
        stage_system_header jerror.h || true
        verify_jpeg_prefix
    fi
    ensure_zlib

    local jpeg_include="$PREFIX/include"
    local zlib_include="$PREFIX/include"
    local jpeg_library="$PREFIX/lib/libjpeg.a"
    local zlib_library="$PREFIX/lib/libz.a"

    local macos_deploy_args=()
    if [[ "$(uname -s)" == "Darwin" ]]; then
        macos_deploy_args=(-DCMAKE_OSX_DEPLOYMENT_TARGET="$MACOSX_DEPLOYMENT_TARGET")
    fi

    cmake -S "$source_dir" -B "$BUILD_ROOT/tiff-build" \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$PREFIX" \
        -DBUILD_SHARED_LIBS=OFF \
        -Dtiff-tools=OFF \
        -Dtiff-tests=OFF \
        -Dtiff-contrib=OFF \
        -Dtiff-docs=OFF \
        -Dcxx=OFF \
        -Dwebp=OFF \
        -Dlerc=OFF \
        -Djbig=OFF \
        -Dzstd=OFF \
        -Dlibdeflate=OFF \
        -Dlzma=OFF \
        -DCMAKE_PREFIX_PATH="$PREFIX" \
        -DCMAKE_FIND_LIBRARY_SUFFIXES=".a" \
        -DZLIB_INCLUDE_DIR="$zlib_include" \
        -DZLIB_LIBRARY="$zlib_library" \
        -DJPEG_INCLUDE_DIR="$jpeg_include" \
        -DJPEG_LIBRARY="$jpeg_library" \
        ${macos_deploy_args[@]+"${macos_deploy_args[@]}"}
    # The include directory the compile will actually use is worth reporting:
    # a header that is not found is otherwise reported by the compiler
    # without saying where it was looked for.
    if [[ -f "$BUILD_ROOT/tiff-build/CMakeCache.txt" ]]; then
        log "libtiff was configured with:"
        grep -E "^JPEG_(INCLUDE_DIR|LIBRARY):" "$BUILD_ROOT/tiff-build/CMakeCache.txt" || true
    fi
    cmake --build "$BUILD_ROOT/tiff-build" --parallel "$BUILD_JOBS"
    cmake --install "$BUILD_ROOT/tiff-build"

    [[ -f "$PREFIX/lib/libtiff.a" ]] || fail "libtiff was not built"
    log "libtiff ${TIFF_VERSION} built"
}

# Build zlib into the private prefix.
#
# The static build links zlib into the staged executable, so the archive has
# to carry the same deployment target as the rest of the bundle. The archive
# of the operating system is used where one exists, because it is built for
# the oldest system that the distribution supports. macOS has no static zlib
# outside the SDK stub, and a Homebrew archive is built for the current
# macOS release, so zlib is compiled from source there.
build_zlib() {
    log "Building zlib ${ZLIB_VERSION} (static)"
    local tarball="$DOWNLOAD_DIR/zlib-${ZLIB_VERSION}.tar.gz"
    local source_dir="$BUILD_ROOT/zlib-${ZLIB_VERSION}"

    download "$ZLIB_URL" "$tarball"
    rm -rf "$source_dir"
    tar xzf "$tarball" -C "$BUILD_ROOT"

    local cflags="-O2 -fPIC"
    if [[ "$(uname -s)" == "Darwin" ]]; then
        cflags="$cflags -mmacosx-version-min=$MACOSX_DEPLOYMENT_TARGET"
    fi

    (
        cd "$source_dir"
        CFLAGS="$cflags" ./configure --prefix="$PREFIX" --static
        make -j"$BUILD_JOBS"
        make install
    ) || fail "zlib failed to build"

    [[ -f "$PREFIX/lib/libz.a" ]] || fail "libz.a was not built"

    # A shared copy would silently win over the static archive at link time.
    rm -f "$PREFIX"/lib/libz.so* "$PREFIX"/lib/libz.dylib* "$PREFIX"/lib/libz.1*

    log "zlib ${ZLIB_VERSION} built"
}

# Provide a static zlib in the private prefix.
ensure_zlib() {
    if [[ "$(uname -s)" == "Darwin" || "$FORCE_SOURCE_LIBS" == "1" ]]; then
        build_zlib
        return 0
    fi
    stage_static_archive z || fail "libz.a is required to build libtiff statically"
    stage_system_header zlib.h || true
    stage_system_header zconf.h || true
}

# Build libpng into the private prefix.
#
# Leptonica reads and writes PNG images through libpng, and PDF Studio feeds
# the rendered PDF pages to Tesseract as PNG, so the support cannot be left
# out. The archive of the operating system is used where one exists; on
# macOS the library is compiled from source, because a Homebrew archive is
# built for the current macOS release.
build_libpng() {
    log "Building libpng ${LIBPNG_VERSION} (static)"
    local tarball="$DOWNLOAD_DIR/libpng-${LIBPNG_VERSION}.tar.gz"
    local source_dir="$BUILD_ROOT/libpng-${LIBPNG_VERSION}"

    download "$LIBPNG_URL" "$tarball"
    rm -rf "$source_dir"
    tar xzf "$tarball" -C "$BUILD_ROOT"

    local cflags="-O2 -fPIC"
    if [[ "$(uname -s)" == "Darwin" ]]; then
        cflags="$cflags -mmacosx-version-min=$MACOSX_DEPLOYMENT_TARGET"
    fi

    (
        cd "$source_dir"
        CPPFLAGS="-I$PREFIX/include ${CPPFLAGS:-}" \
        LDFLAGS="-L$PREFIX/lib ${LDFLAGS:-}" \
        CFLAGS="$cflags" \
        ./configure --prefix="$PREFIX" --enable-static --disable-shared
        make -j"$BUILD_JOBS"
        make install
    ) || fail "libpng failed to build"

    [[ -f "$PREFIX/lib/libpng16.a" ]] || fail "libpng16.a was not built"

    # A shared copy would silently win over the static archive at link time.
    rm -f "$PREFIX"/lib/libpng16.so* "$PREFIX"/lib/libpng16.dylib* \
        "$PREFIX"/lib/libpng16.16*

    # Leptonica asks for the library as "-lpng" when it cannot find it
    # through pkg-config, and the archive of libpng is called "libpng16.a".
    # A link under the short name keeps that lookup working, whichever way
    # the configure script decides to find the library.
    #
    # libpng installs that short name itself: its install rule links every
    # known file name to the one the library is really called, so "libpng.a"
    # already points at "libpng16.a" when the install has run. Copying the
    # archive onto that link would fail, because a copy of a file onto
    # itself is refused with a message about the two files being identical.
    if [[ -e "$PREFIX/lib/libpng.a" ]]; then
        log "libpng.a is already in the prefix"
    else
        ln -sf libpng16.a "$PREFIX/lib/libpng.a"
    fi

    log "libpng ${LIBPNG_VERSION} built"
}

# Provide a static libpng in the private prefix.
ensure_libpng() {
    if [[ "$(uname -s)" == "Darwin" || "$FORCE_SOURCE_LIBS" == "1" ]]; then
        build_libpng
        return 0
    fi
    stage_static_archive png16 || fail "libpng16.a is required to build Leptonica statically"
}

# Build Leptonica into the private prefix.
build_leptonica() {
    log "Building Leptonica ${LEPTONICA_VERSION} (static, with TIFF and JPEG)"
    local tarball="$DOWNLOAD_DIR/leptonica-${LEPTONICA_VERSION}.tar.gz"
    local source_dir="$BUILD_ROOT/leptonica-${LEPTONICA_VERSION}"

    download "$LEPTONICA_URL" "$tarball"
    rm -rf "$source_dir"
    tar xzf "$tarball" -C "$BUILD_ROOT"

    local extra_cflags=()
    local extra_ldflags=()
    if [[ -d "$SYSROOT/usr/include" ]]; then
        extra_cflags=(-I"$SYSROOT/usr/include")
        extra_ldflags=(-L"$SYSROOT/lib")
    fi

    # macOS links every object against the deployment target of the SDK it
    # was built with. Without this the compiler uses the SDK's own target,
    # which on a current build machine is macOS 15, and the resulting
    # library refuses to load on anything older.
    if [[ "$(uname -s)" == "Darwin" ]]; then
        extra_cflags=(-mmacosx-version-min="$MACOSX_DEPLOYMENT_TARGET" "${extra_cflags[@]+"${extra_cflags[@]}"}")
        extra_ldflags=("-mmacosx-version-min=$MACOSX_DEPLOYMENT_TARGET" "${extra_ldflags[@]+"${extra_ldflags[@]}"}")
    fi

    # Homebrew keeps its pkg-config files outside the default search path.
    local pkg_config_path="$PREFIX/lib/pkgconfig"
    local brew_pc
    for brew_pc in /opt/homebrew/opt/*/lib/pkgconfig /usr/local/opt/*/lib/pkgconfig; do
        [[ -d "$brew_pc" ]] || continue
        pkg_config_path="$pkg_config_path:$brew_pc"
    done

    # Leptonica links against PNG, so its archive has to be in the prefix for
    # the final static link of Tesseract.
    ensure_libpng
    stage_static_archive jpeg || true
    stage_static_archive z || true

    # Leptonica finds its dependencies either through pkg-config or through
    # a link test with the short library names. Neither is reliable here:
    # the pkg-config files of the prefix use the versioned names
    # ("libpng16", not "libpng"), and the link test looks for a shared
    # library that macOS does not have. The locations are therefore passed
    # explicitly, which makes the build independent of what happens to be
    # installed on the build machine.
    #
    # The values are exported rather than written as a prefix of the
    # configure command: a word that is produced by an expansion is not an
    # assignment to the shell, so it would be passed to the configure script
    # as a positional argument instead of an environment variable.
    local libpng_cflags=""
    local libpng_libs=""
    local zlib_cflags=""
    local zlib_libs=""
    local jpeg_cflags=""
    local jpeg_libs=""
    local libtiff_cflags=""
    local libtiff_libs=""
    if [[ -f "$PREFIX/include/png.h" ]]; then
        libpng_cflags="-I$PREFIX/include"
    fi
    if [[ -f "$PREFIX/lib/libpng16.a" ]]; then
        libpng_libs="-L$PREFIX/lib -lpng16"
    fi
    if [[ -f "$PREFIX/include/zlib.h" ]]; then
        zlib_cflags="-I$PREFIX/include"
    fi
    if [[ -f "$PREFIX/lib/libz.a" ]]; then
        zlib_libs="-L$PREFIX/lib -lz"
    fi
    if [[ -f "$PREFIX/include/jpeglib.h" ]]; then
        jpeg_cflags="-I$PREFIX/include"
    fi
    if [[ -f "$PREFIX/lib/libjpeg.a" ]]; then
        jpeg_libs="-L$PREFIX/lib -ljpeg"
    fi
    if [[ -f "$PREFIX/include/tiff.h" ]]; then
        libtiff_cflags="-I$PREFIX/include"
    fi
    if [[ -f "$PREFIX/lib/libtiff.a" ]]; then
        libtiff_libs="-L$PREFIX/lib -ltiff"
    fi
    log "Leptonica dependencies: ${libpng_libs:-none} ${zlib_libs:-none} ${jpeg_libs:-none} ${libtiff_libs:-none}"

    (
        cd "$source_dir"
        export PKG_CONFIG_PATH="$pkg_config_path:${PKG_CONFIG_PATH:-}"
        # The extra flags are joined with a space instead of being expanded
        # as an array: an array cannot be embedded in a string without
        # either losing the individual flags or adding quote characters to
        # them, and a quote character in a compiler flag is a syntax error.
        export CPPFLAGS="-I$PREFIX/include ${extra_cflags[@]+${extra_cflags[*]}}"
        export LDFLAGS="-L$PREFIX/lib ${extra_ldflags[@]+${extra_ldflags[*]}}"
        export LIBPNG_CFLAGS="$libpng_cflags"
        export LIBPNG_LIBS="$libpng_libs"
        export ZLIB_CFLAGS="$zlib_cflags"
        export ZLIB_LIBS="$zlib_libs"
        export JPEG_CFLAGS="$jpeg_cflags"
        export JPEG_LIBS="$jpeg_libs"
        export LIBTIFF_CFLAGS="$libtiff_cflags"
        export LIBTIFF_LIBS="$libtiff_libs"
        ./configure \
            --prefix="$PREFIX" \
            --enable-static \
            --disable-shared \
            --without-libwebp \
            --without-giflib \
            --without-libopenjpeg
    ) || fail "Leptonica configure failed"

    # Only the library is needed. The optional command line utilities in
    # prog/ pull in extra codecs that are irrelevant for OCR.
    make -C "$source_dir/src" -j"$BUILD_JOBS" || fail "Leptonica failed to build"
    make -C "$source_dir/src" install || fail "Leptonica failed to install"

    [[ -f "$PREFIX/lib/libleptonica.a" ]] || fail "libleptonica.a was not produced"

    # A shared copy would silently win over the static archive at link time.
    rm -f "$PREFIX"/lib/libleptonica.so* "$PREFIX"/lib/libleptonica.la

    # Leptonica installs its headers flat in include/leptonica. Some tools
    # include them as <lept/allheaders.h> or <leptonica/allheaders.h>, so
    # provide both spellings.
    mkdir -p "$PREFIX/include/leptonica/lept" "$PREFIX/include/leptonica/leptonica"
    local header
    for header in "$PREFIX"/include/leptonica/*.h; do
        [[ -f "$header" ]] || continue
        ln -sf "../$(basename "$header")" "$PREFIX/include/leptonica/lept/$(basename "$header")"
        ln -sf "../$(basename "$header")" "$PREFIX/include/leptonica/leptonica/$(basename "$header")"
    done

    write_leptonica_pkgconfig
    write_leptonica_cmake_config
    log "Leptonica ${LEPTONICA_VERSION} built"
}

static_link_libraries() {
    # The private dependencies of the static Leptonica archive have to appear
    # after it on the link line. The generated LeptonicaConfig.cmake already
    # publishes the full ordered closure, so this list is only used for
    # diagnostics.
    local names=()
    local candidate
    for candidate in tiff jpeg png16 z; do
        if [[ -f "$PREFIX/lib/lib${candidate}.a" ]]; then
            names+=("-l${candidate}")
        fi
    done
    names+=("-lm")
    printf '%s ' "${names[@]}"
}

build_tesseract_static() {
    log "Building Tesseract ${SOURCE_VERSION} (static)"

    local linker_flags="-L$PREFIX/lib"
    if [[ "$(uname -s)" != "Darwin" ]]; then
        # Remove the C++ runtime from the dependency list so the staged
        # binary only needs libc and libm.
        linker_flags="$linker_flags -static-libstdc++ -static-libgcc"
    fi

    local macos_deploy_args=()
    local openmp_args=()
    if [[ "$(uname -s)" == "Darwin" ]]; then
        macos_deploy_args=(-DCMAKE_OSX_DEPLOYMENT_TARGET="$MACOSX_DEPLOYMENT_TARGET")
        # OpenMP would link the staged executable against the OpenMP runtime
        # of the build machine. On macOS that runtime is a Homebrew library,
        # and a Homebrew library is built for the current macOS release, so
        # it would drag the minimum system version of the bundle up with it.
        # The static build therefore runs without OpenMP, exactly like the
        # static build on Linux.
        openmp_args=(-DOPENMP_BUILD=OFF)
    fi

    cmake -S "$SOURCE_DIR" -B "$BUILD_ROOT/cmake" \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$INSTALL_ROOT" \
        -DBUILD_SHARED_LIBS=OFF \
        -DBUILD_TESTS=OFF \
        -DBUILD_TRAINING_TOOLS=OFF \
        -DDISABLE_CURL=ON \
        -DDISABLE_ARCHIVE=ON \
        -DLeptonica_DIR="$PREFIX/lib/cmake/Leptonica" \
        -DCMAKE_PREFIX_PATH="$PREFIX" \
        -DCMAKE_FIND_LIBRARY_SUFFIXES=".a" \
        -DCMAKE_EXE_LINKER_FLAGS="$linker_flags" \
        ${openmp_args[@]+"${openmp_args[@]}"} \
        ${macos_deploy_args[@]+"${macos_deploy_args[@]}"}
    cmake --build "$BUILD_ROOT/cmake" --parallel "$BUILD_JOBS"
    cmake --install "$BUILD_ROOT/cmake"

    [[ -x "$INSTALL_ROOT/bin/tesseract" ]] || fail "Tesseract build did not produce a binary"
}

build_tesseract_system() {
    log "Building Tesseract ${SOURCE_VERSION} against the system Leptonica"
    local generator_args=()
    if have ninja; then
        generator_args=(-G Ninja)
    fi
    if [[ "$(uname -s)" == "Darwin" ]]; then
        local install_rpath="@loader_path"
    else
        local install_rpath='$ORIGIN'
    fi

    # Homebrew keeps its pkg-config files and the Leptonica package config
    # outside the paths CMake searches by default, so a build on macOS points
    # at the prefix explicitly. Without this the build cannot find the
    # Leptonica that was just installed by Homebrew.
    local prefix_args=()
    if [[ "$(uname -s)" == "Darwin" ]] && have brew; then
        local brew_prefix
        brew_prefix="$(brew --prefix)"
        prefix_args=(-DCMAKE_PREFIX_PATH="$brew_prefix")
        export PKG_CONFIG_PATH="$brew_prefix/lib/pkgconfig:$brew_prefix/opt/leptonica/lib/pkgconfig:${PKG_CONFIG_PATH:-}"
    fi

    # The Homebrew libraries are built for the current macOS release, and the
    # Tesseract executable inherits their deployment target when it is linked
    # against them. Setting the target here keeps the executable loadable on
    # the older systems the installer claims to support.
    local macos_deploy_args=()
    if [[ "$(uname -s)" == "Darwin" ]]; then
        macos_deploy_args=(-DCMAKE_OSX_DEPLOYMENT_TARGET="$MACOSX_DEPLOYMENT_TARGET")
    fi

    cmake \
        -S "$SOURCE_DIR" \
        -B "$BUILD_ROOT/cmake" \
        ${generator_args[@]+"${generator_args[@]}"} \
        ${prefix_args[@]+"${prefix_args[@]}"} \
        ${macos_deploy_args[@]+"${macos_deploy_args[@]}"} \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$INSTALL_ROOT" \
        -DCMAKE_INSTALL_RPATH="$install_rpath" \
        -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON \
        -DBUILD_SHARED_LIBS=OFF \
        -DBUILD_TESTS=OFF \
        -DBUILD_TRAINING_TOOLS=OFF \
        -DDISABLE_CURL=ON \
        -DINSTALL_CONFIGS=ON || return 1

    cmake --build "$BUILD_ROOT/cmake" --parallel "$BUILD_JOBS" || return 1
    cmake --install "$BUILD_ROOT/cmake" || return 1
}

# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

install_dependencies

rm -rf "$BUILD_ROOT" "$OUTPUT_DIR"
mkdir -p "$BUILD_ROOT" "$INSTALL_ROOT" "$OUTPUT_DIR/bin" "$OUTPUT_DIR/share/tessdata" "$DOWNLOAD_DIR"

if [[ "$NO_ROOT" == "1" && "$(uname -s)" == "Linux" ]]; then
    fetch_linux_headers
    stage_sysroot
fi

if [[ "$USE_STATIC" == "1" ]]; then
    mkdir -p "$PREFIX/include" "$PREFIX/lib" "$PREFIX/lib/pkgconfig"
    build_libtiff
    build_leptonica
    build_tesseract_static
else
    if ! build_tesseract_system; then
        echo "warning: the system build failed; falling back to the static build" >&2
        rm -rf "$INSTALL_ROOT"
        mkdir -p "$INSTALL_ROOT"
        USE_STATIC=1
        mkdir -p "$PREFIX/include" "$PREFIX/lib" "$PREFIX/lib/pkgconfig"
        build_libtiff
        build_leptonica
        build_tesseract_static
    fi
fi

BUILT_TESSERACT="$INSTALL_ROOT/bin/tesseract"
[[ -x "$BUILT_TESSERACT" ]] || fail "Tesseract build did not produce $BUILT_TESSERACT"

log "Staging the Tesseract executable"
install -m 755 "$BUILT_TESSERACT" "$OUTPUT_DIR/bin/tesseract"

if [[ -d "$INSTALL_ROOT/share/tessdata" ]]; then
    cp -a "$INSTALL_ROOT/share/tessdata/." "$OUTPUT_DIR/share/tessdata/"
fi

log "Downloading English trained data"
download "$TRAINEDDATA_URL" "$OUTPUT_DIR/share/tessdata/eng.traineddata"
[[ -s "$OUTPUT_DIR/share/tessdata/eng.traineddata" ]] || fail "downloaded eng.traineddata is empty"

if [[ -n "$TESSDATA_BEST_DIR" ]]; then
    [[ -d "$TESSDATA_BEST_DIR" ]] || fail "tessdata_best directory not found: $TESSDATA_BEST_DIR"
    log "Staging optional tessdata_best language files"
    mkdir -p "$OUTPUT_DIR/share/tessdata_best"
    for traineddata in "$TESSDATA_BEST_DIR"/*.traineddata; do
        [[ -f "$traineddata" ]] || continue
        cp -f "$traineddata" "$OUTPUT_DIR/share/tessdata_best/"
    done
fi

if [[ "$USE_STATIC" != "1" ]]; then
    bundle_linux_libraries() {
        have ldd || fail "ldd is required to bundle Linux runtime libraries"
        have patchelf || fail "patchelf is required to bundle Linux runtime libraries"

        log "Bundling non-core Linux runtime libraries"
        local queue=("$OUTPUT_DIR/bin/tesseract")
        local target library library_name
        while [[ ${#queue[@]} -gt 0 ]]; do
            target="${queue[0]}"
            queue=("${queue[@]:1}")
            while read -r _ library _; do
                [[ -n "$library" && "$library" != "not" ]] || continue
                [[ "$library" == /* ]] || continue
                library_name="$(basename "$library")"
                case "$library_name" in
                    libc.so.*|libm.so.*|libdl.so.*|libpthread.so.*|librt.so.*|libresolv.so.*|ld-linux-*.so.*)
                        continue
                        ;;
                esac
                if [[ ! -e "$OUTPUT_DIR/bin/$library_name" ]]; then
                    cp -L "$library" "$OUTPUT_DIR/bin/$library_name"
                    chmod 755 "$OUTPUT_DIR/bin/$library_name"
                    queue+=("$OUTPUT_DIR/bin/$library_name")
                fi
            done < <(ldd "$target")
        done

        patchelf --force-rpath --set-rpath '$ORIGIN' "$OUTPUT_DIR/bin/tesseract"
        for library in "$OUTPUT_DIR"/bin/*.so*; do
            [[ -f "$library" ]] || continue
            patchelf --force-rpath --set-rpath '$ORIGIN' "$library"
        done
    }

    bundle_macos_libraries() {
        have otool || fail "otool is required to bundle macOS runtime libraries"
        have install_name_tool || fail "install_name_tool is required to bundle macOS runtime libraries"

        log "Bundling non-system macOS runtime libraries"

        # The private dependencies of a Homebrew library sit in the keg of the
        # library itself, and the keg publishes where they are with an LC_RPATH
        # entry. That is where dyld resolves an '@rpath' reference from, so the
        # resolver below follows the same rule instead of searching the whole
        # filesystem and hoping the first match is the right keg.
        local search_dirs=""
        local target dependency dependency_name source_path shipped_dir

        # Print the LC_RPATH paths of a Mach-O image. The output of otool -l can
        # vary slightly between macOS versions, so a simple grep for the path
        # line is more robust than an awk state machine.
        image_rpaths() {
            otool -l "$1" 2>/dev/null | grep '^[[:space:]]*path[[:space:]]' | awk '{print $2}'
        }

        # The name a Mach-O header references and the same library without the
        # version suffix. The name the staged file is installed under is decided
        # by this script, so a library that only differs in its version number
        # is usable.
        name_candidates() {
            local name="$1"
            local stripped="${name%.*}"
            stripped="${stripped%.*}"
            printf '%s\n' "$name"
            if [[ -n "$stripped" && "${stripped}.dylib" != "$name" ]]; then
                printf '%s.dylib\n' "$stripped"
            fi
        }

        local queue=("$OUTPUT_DIR/bin/tesseract")
        while [[ ${#queue[@]} -gt 0 ]]; do
            target="${queue[0]}"
            queue=(${queue[@]+"${queue[@]:1}"})
            while read -r dependency; do
                [[ -n "$dependency" ]] || continue
                case "$dependency" in
                    /System/*|/usr/lib/*)
                        continue
                        ;;
                esac
                dependency_name="$(basename "$dependency")"

                source_path=""
                if [[ "$dependency" == @* ]]; then
                    if [[ -f "$OUTPUT_DIR/bin/$dependency_name" ]]; then
                        source_path="$OUTPUT_DIR/bin/$dependency_name"
                    fi
                else
                    source_path="$dependency"
                fi

                if [[ ! -f "$source_path" ]]; then
                    local candidate_dirs name
                    candidate_dirs="$(image_rpaths "$target" | tr '\n' ' ')"
                    candidate_dirs="$candidate_dirs $search_dirs /opt/homebrew/lib /usr/local/lib"
                    for candidate in /opt/homebrew/opt/*/lib /usr/local/opt/*/lib; do
                        [[ -d "$candidate" ]] || continue
                        candidate_dirs="$candidate_dirs $candidate"
                    done

                    source_path=""
                    for candidate in $candidate_dirs; do
                        [[ -d "$candidate" ]] || continue
                        for name in $(name_candidates "$dependency_name"); do
                            if [[ -f "$candidate/$name" ]]; then
                                source_path="$candidate/$name"
                                break
                            fi
                        done
                        [[ -n "$source_path" ]] && break
                    done
                fi

                if [[ ! -f "$source_path" ]]; then
                    for prefix in /opt/homebrew /usr/local; do
                        for name in $(name_candidates "$dependency_name"); do
                            source_path="$(find -L "$prefix" -type f -name "$name" \
                                -print 2>/dev/null | head -n 1 || true)"
                            [[ -n "$source_path" ]] && break
                        done
                        [[ -n "$source_path" ]] && break
                    done
                fi

                if [[ ! -f "$source_path" ]]; then
                    echo "Searched these directories for $dependency_name:" >&2
                    for candidate in "$OUTPUT_DIR/bin" $candidate_dirs; do
                        echo "  $candidate: $(ls -1 "$candidate" 2>/dev/null | wc -l | tr -d ' ') entries" >&2
                    done
                    echo "The Mach-O header of $target:" >&2
                    otool -L "$target" >&2 || true
                    fail "could not locate macOS dependency $dependency"
                fi

                if [[ ! -e "$OUTPUT_DIR/bin/$dependency_name" ]]; then
                    cp -L "$source_path" "$OUTPUT_DIR/bin/$dependency_name"
                    chmod 755 "$OUTPUT_DIR/bin/$dependency_name"
                    queue+=("$OUTPUT_DIR/bin/$dependency_name")
                    if [[ "$dependency_name" == *.dylib ]]; then
                        install_name_tool -id "@rpath/$dependency_name" \
                            "$OUTPUT_DIR/bin/$dependency_name" || exit 1
                    fi
                    shipped_dir="$(dirname "$source_path")"
                    case " $search_dirs " in
                        *" $shipped_dir "*) ;;
                        *) search_dirs="$search_dirs $shipped_dir " ;;
                    esac
                fi
                install_name_tool -change "$dependency" "@loader_path/$dependency_name" "$target" || exit 1
            done < <(otool -L "$target" | awk 'NR > 1 {print $1}')
        done

        # Add a run path to an image, but only when it does not have it
        # already. install_name_tool refuses a duplicate with "option
        # '-add_rpath @loader_path' would duplicate path", and the Homebrew
        # libraries already carry that entry, so the check has to come first.
        add_rpath_once() {
            local binary="$1"
            local path="$2"
            if image_rpaths "$binary" | grep -Fxq "$path"; then
                return 0
            fi
            install_name_tool -add_rpath "$path" "$binary" || exit 1
        }

        add_rpath_once "$OUTPUT_DIR/bin/tesseract" '@loader_path'
        for library in "$OUTPUT_DIR"/bin/*.dylib; do
            [[ -f "$library" ]] || continue
            add_rpath_once "$library" '@loader_path'
        done
        if have codesign; then
            # The libraries are signed before the executable, from the inside
            # out. install_name_tool invalidates the signature that the
            # Homebrew libraries already carry, so the old signature is
            # removed first and an ad-hoc one is added afterwards.
            #
            # A library that still refuses to be signed is reported as a
            # warning rather than stopping the build: the staged runtime is
            # verified by running it a few lines further down, and that check
            # is the one that decides whether the runtime works. Aborting
            # here would hide that answer behind a signing error.
            sign_macos_binary() {
                local binary="$1"
                if codesign --force --sign - "$binary" >/dev/null 2>&1; then
                    return 0
                fi
                codesign --remove-signature "$binary" >/dev/null 2>&1 || true
                codesign --force --sign - "$binary" >/dev/null 2>&1
            }
            for library in "$OUTPUT_DIR"/bin/*.dylib; do
                [[ -f "$library" ]] || continue
                if ! sign_macos_binary "$library"; then
                    log "warning: could not code-sign $library"
                fi
            done
            if ! sign_macos_binary "$OUTPUT_DIR/bin/tesseract"; then
                log "warning: could not code-sign $OUTPUT_DIR/bin/tesseract"
            fi
        fi
    }

    if [[ "$(uname -s)" == "Darwin" ]]; then
        bundle_macos_libraries
    else
        bundle_linux_libraries
    fi
fi

log "Verifying the staged Tesseract runtime"
(
    cd "$OUTPUT_DIR/bin"
    TESSDATA_PREFIX="$OUTPUT_DIR/share/tessdata" ./tesseract --version
    TESSDATA_PREFIX="$OUTPUT_DIR/share/tessdata" ./tesseract --list-langs
)

# The staged binary must be able to load English and must not report missing
# image codec support. Leptonica built without TIFF prints "pixReadMemTiff:
# function not present" and "bmfCreate: font pixa not made" on every run.
LANG_OUTPUT="$(TESSDATA_PREFIX="$OUTPUT_DIR/share/tessdata" "$OUTPUT_DIR/bin/tesseract" --list-langs 2>&1 || true)"
if grep -qE "function not present|font pixa not made" <<< "$LANG_OUTPUT"; then
    echo "$LANG_OUTPUT" >&2
    fail "the staged Tesseract reports missing image codec support; rebuild Leptonica with TIFF, JPEG and zlib"
fi
if ! grep -qE "^[[:space:]]*eng[[:space:]]*$" <<< "$LANG_OUTPUT"; then
    echo "$LANG_OUTPUT" >&2
    fail "the staged Tesseract cannot load the English language data"
fi

if [[ "$(uname -s)" != "Darwin" ]] && have ldd; then
    log "Runtime dependencies"
    ldd "$OUTPUT_DIR/bin/tesseract" || true
fi

# Check the staged runtime on macOS.
#
# The staged runtime is the part of the bundle that is built outside the
# Python dependency set, so it is the part that can break the minimum
# system version. Two things are checked here:
#
#   * every Mach-O file of the stage links against nothing but the
#     libraries of the operating system. A library from anywhere else - a
#     Homebrew keg, for instance - is built for the macOS release of the
#     build machine and refuses to load on an older system.
#   * the deployment target of every Mach-O file of the stage is not newer
#     than the target the bundle claims to support.
#
# The published v0.1.0 bundle shipped a Homebrew libzstd that required
# macOS 15, and the installer refused to start on anything older. The
# check below is what stops the same thing from happening again.
#
# The check is a function of its own: the variables it works with are
# declared "local", and "local" is only allowed inside a function. The
# check used to be a block at the top level of the script, where the shell
# refused to run it with "local: can only be used in a function".
check_macos_deployment_target() {
    log "Checking the staged Tesseract against the deployment target"

    # Every Mach-O file in the stage is checked, not only the executable.
    # A library that was copied into the stage by accident would otherwise
    # travel into the bundle unnoticed.
    local stage_binary
    while IFS= read -r -d '' stage_binary; do
        # A file that is not a Mach-O binary has no slices and otool refuses
        # it; the magic number tells the two apart.
        local magic
        magic="$(LC_ALL=C head -c 4 "$stage_binary" | od -An -tx1 | tr -d ' \n')"
        case "$magic" in
            cffaedfe|cefaedfe|cafebabe|bebafeca) ;;
            *) continue ;;
        esac

        local external_dependencies=""
        while read -r dependency; do
            [[ -n "$dependency" ]] || continue
            case "$dependency" in
                /System/*|/usr/lib/*) ;;
                *) external_dependencies="$external_dependencies $dependency" ;;
            esac
        done < <(otool -L "$stage_binary" | awk 'NR > 1 {print $1}')

        if [[ -n "$external_dependencies" ]]; then
            echo "The staged file $stage_binary links against:$external_dependencies" >&2
            fail "the staged Tesseract runtime must not depend on a library outside the operating system"
        fi

        # A universal binary records a target per slice, so every recorded
        # target is compared with the floor.
        local build_versions
        build_versions="$(otool -l "$stage_binary" | awk '
            /LC_BUILD_VERSION/ { kind = "minos"; next }
            /LC_VERSION_MIN_MACOSX/ { kind = "version"; next }
            kind != "" && $1 == kind { print $2; kind = "" }
        ')"
        local build_version
        for build_version in $build_versions; do
            log "The staged file $stage_binary is built for macOS $build_version"
            # The comparison is done with awk rather than "sort -V", because the
            # sort of macOS has no version ordering.
            if ! awk -v built="$build_version" -v floor="$MACOSX_DEPLOYMENT_TARGET" '
                BEGIN {
                    split(built, x, ".");
                    split(floor, y, ".");
                    for (i = 1; i <= 2; i++) {
                        if ((x[i] + 0) < (y[i] + 0)) exit 0;
                        if ((x[i] + 0) > (y[i] + 0)) exit 1;
                    }
                    exit 0;
                }
            '; then
                fail "$stage_binary requires macOS $build_version, but the bundle claims to support $MACOSX_DEPLOYMENT_TARGET"
            fi
        done
        if [[ -z "$build_versions" ]]; then
            log "warning: $stage_binary does not record a deployment target"
        fi
    done < <(find "$OUTPUT_DIR" -type f -print0)
}

if [[ "$(uname -s)" == "Darwin" ]]; then
    check_macos_deployment_target
fi

log "Built Tesseract 5.5.1 stage: $OUTPUT_DIR"
