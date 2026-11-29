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

# Build the frozen Windows application with PyInstaller under Wine.
#
#   usage: build_app_wine.sh <wine-prefix> [repo-root]
#
# PyInstaller cannot cross-compile a native Qt/ONNX bundle, so the Windows
# application is frozen by a Windows Python interpreter. This script runs that
# interpreter under Wine, which makes a Windows MSI buildable on Linux.
#
# Prerequisites:
#
#   * a Wine prefix with a 64-bit Windows Python (see setup_wine_python.sh)
#   * a Windows virtual environment with the pinned build requirements
#     (see packaging/windows/requirements-build.txt)
#   * the Windows Tesseract runtime staged in
#     packaging/tesseract/stage-win (see fetch_windows_tesseract.py)
#
# Wine cannot initialise the Python standard streams when the output is
# redirected straight to a file, so every Wine command is piped through tee.
set -euo pipefail

PREFIX="${1:?wine prefix}"
REPO="${2:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
LOG="${LOG:-${TMPDIR:-/tmp}/pdfstudio-wine-pyinstaller.log}"

export WINEPREFIX="$PREFIX"
export WINEARCH=win64
export WINEDLLOVERRIDES="mscoree,mshtml="
export WINEDEBUG=-all
export PYTHONPATH="$REPO/src"
export PDFSTUDIO_TESSERACT_STAGE="${PDFSTUDIO_TESSERACT_STAGE:-$REPO/packaging/tesseract/stage-win}"

VENV_PY="$REPO/.venv-windows/Scripts/python.exe"

# The Windows bundle is built into its own directory, so the Linux bundle in
# dist/ is not overwritten and the two architectures never mix.
DISTPATH="$REPO/build/windows-dist"
WORKPATH="$REPO/build/windows-work"

wrun() {
    wine "$@" 2>&1 | tee -a "$LOG"
    return "${PIPESTATUS[0]}"
}

if [ ! -f "$VENV_PY" ]; then
    echo "error: $VENV_PY is missing; create the Windows virtual environment first" >&2
    exit 1
fi

: > "$LOG"

cd "$REPO"

echo "==> Building the brand assets"
# The brand assets are committed, and a different Pillow version writes
# different PNG bytes. The build reuses the committed files so that the
# Windows bundle ships exactly what the repository contains.
wrun "$VENV_PY" packaging/build_assets.py --only-if-changed

echo "==> Cleaning the previous build"
rm -rf "$DISTPATH" "$WORKPATH"

echo "==> Running PyInstaller"
wrun "$VENV_PY" -m PyInstaller --noconfirm --clean \
    --distpath "$DISTPATH" --workpath "$WORKPATH" \
    packaging/pdfstudio.spec

if [ ! -f "$DISTPATH/pdfstudio/pdfstudio.exe" ]; then
    echo "error: PyInstaller did not produce $DISTPATH/pdfstudio/pdfstudio.exe" >&2
    exit 1
fi

echo "==> The frozen application is ready: $DISTPATH/pdfstudio"
