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

# Build the PDF Studio Windows installer (MSI) on Linux.
#
#   usage: build_msi_linux.sh <frozen-app-dir> <output-dir>
#
# The frozen application is produced by packaging/windows/build_app_wine.sh,
# which runs PyInstaller under Wine. This script turns that directory into an
# MSI with the native msitools WiX compiler (wixl), so no Windows machine is
# needed.
#
# Prerequisites (all installed into a local prefix, no root required):
#
#   * wixl and wixl-heat from the Debian `wixl` package
#   * msitools (msiextract, msiinfo) for verification
#
# The tools are looked up in $WIXL_BIN, then on $PATH.
set -euo pipefail

SOURCE_DIR="${1:?frozen application directory}"
OUTPUT_DIR="${2:?output directory}"
ROOT="${ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"

# The local prefix that holds wixl and its libraries.
TOOLS_PREFIX="${TOOLS_PREFIX:-/tmp/opencode/tools/wixl}"
MSI_TOOLS_PREFIX="${MSI_TOOLS_PREFIX:-/tmp/opencode/tools/root}"

# wixl and msitools need their shared libraries; the system copies are too
# old for the Debian build of wixl.
export LD_LIBRARY_PATH="${TOOLS_PREFIX}/usr/lib/x86_64-linux-gnu:${MSI_TOOLS_PREFIX}/usr/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"

find_tool() {
    local name="$1"
    if [ -n "${WIXL_BIN:-}" ] && [ -x "${WIXL_BIN}/${name}" ]; then
        echo "${WIXL_BIN}/${name}"
        return 0
    fi
    if [ -x "${TOOLS_PREFIX}/usr/bin/${name}" ]; then
        echo "${TOOLS_PREFIX}/usr/bin/${name}"
        return 0
    fi
    if command -v "${name}" >/dev/null 2>&1; then
        command -v "${name}"
        return 0
    fi
    return 1
}

WIXL="$(find_tool wixl)" || {
    echo "error: wixl was not found." >&2
    echo "Install the Debian package 'wixl' (and 'wixl-data'), or point" >&2
    echo "WIXL_BIN at a directory that contains wixl and wixl-heat." >&2
    exit 1
}
WIXL_HEAT="$(find_tool wixl-heat)" || {
    echo "error: wixl-heat was not found; it comes from the 'wixl' package." >&2
    exit 1
}

if [ ! -f "${SOURCE_DIR}/pdfstudio.exe" ]; then
    echo "error: ${SOURCE_DIR}/pdfstudio.exe is missing" >&2
    exit 1
fi

# The version is read straight from the package so that the script works on a
# fresh checkout, without a virtual environment.
VERSION="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' \
    "${ROOT}/src/pdf_studio/__init__.py" | head -1)"
if [ -z "$VERSION" ]; then
    echo "error: could not determine the version from src/pdf_studio/__init__.py" >&2
    exit 1
fi
BUILD_DIR="${ROOT}/build/windows-msi"
MSI="${OUTPUT_DIR}/pdfstudio.msi"
VERSIONED_MSI="${OUTPUT_DIR}/pdfstudio_${VERSION}_x64.msi"

mkdir -p "$BUILD_DIR" "$OUTPUT_DIR"

echo "==> Harvesting the frozen application into WiX XML"
# wixl-heat reads the file list on standard input and writes the component
# group. It keeps the part of every line that follows its --prefix, so the
# full paths are fed in and the prefix is stripped again. The sources are
# referenced through a preprocessor variable so the generated XML does not
# contain absolute paths.
find "$SOURCE_DIR" -mindepth 1 -printf '%p\n' \
    | LC_ALL=C sort \
    | "${WIXL_HEAT}" \
        --directory-ref INSTALLFOLDER \
        --component-group PdfStudioFiles \
        --var var.SourceDir \
        --prefix "${SOURCE_DIR}/" \
        > "${BUILD_DIR}/Files.wxs"

HARVESTED=$(grep -c "<File " "${BUILD_DIR}/Files.wxs" || true)
if [ "${HARVESTED}" -lt 2 ]; then
    echo "error: the harvest produced ${HARVESTED} file(s); expected the whole bundle" >&2
    exit 1
fi
echo "==> Harvested ${HARVESTED} file(s)"

echo "==> Compiling the MSI"
"${WIXL}" \
    --arch x64 \
    --define "SourceDir=${SOURCE_DIR}" \
    --define "AssetsDir=${ROOT}/packaging/assets" \
    --define "WindowsDir=${ROOT}/packaging/windows" \
    --define "Version=${VERSION}" \
    --output "${MSI}" \
    "${ROOT}/packaging/windows/Product.wixl.wxs" \
    "${BUILD_DIR}/Files.wxs"

cp "$MSI" "$VERSIONED_MSI"

# Gate the build on the self-containment check. A package that is missing the
# Python runtime, the OCR models or the Tesseract runtime would still install
# cleanly, so the files are inspected before the installer is published.
if [ "${VERIFY_BUNDLE:-1}" = "1" ]; then
    python3 packaging/verify_bundle.py "$SOURCE_DIR" --require-tesseract \
        || python packaging/verify_bundle.py "$SOURCE_DIR" --require-tesseract
fi

echo "==> Built ${MSI}"
echo "==> Built ${VERSIONED_MSI}"
