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

# Prepare a Wine prefix with a Windows Python for the Linux-side MSI build.
#
#   usage: setup_wine_python.sh <wine-prefix> [python-installer]
#
# The script installs a 64-bit Windows Python into the prefix and creates the
# .venv-windows virtual environment with the pinned build requirements.
#
# The installer is downloaded from python.org when it is not supplied.
set -euo pipefail

PREFIX="${1:?wine prefix}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHON_VERSION="${PYTHON_VERSION:-3.12.10}"
INSTALLER="${2:-/tmp/opencode/python-${PYTHON_VERSION}-amd64.exe}"

REQUIREMENTS="$REPO/packaging/windows/requirements-build.txt"
VENV="$REPO/.venv-windows"

export WINEPREFIX="$PREFIX"
export WINEARCH=win64
export WINEDLLOVERRIDES="mscoree,mshtml="
export WINEDEBUG=-all

# Wine cannot initialise the Python standard streams when the output is
# redirected straight to a file, so every Wine command is piped through tee.
LOG="${LOG:-${TMPDIR:-/tmp}/pdfstudio-wine-venv.log}"
wrun() {
    wine "$@" 2>&1 | tee -a "$LOG"
    return "${PIPESTATUS[0]}"
}

if [ ! -f "$INSTALLER" ]; then
    echo "==> Downloading Python ${PYTHON_VERSION}"
    mkdir -p "$(dirname "$INSTALLER")"
    curl -fsSL -o "$INSTALLER" \
        "https://www.python.org/ftp/python/${PYTHON_VERSION}/python-${PYTHON_VERSION}-amd64.exe"
fi

echo "==> Creating the Wine prefix"
# An existing prefix is left alone: wineboot blocks when another Wine
# process still holds the prefix, and the prefix is already usable.
if [ ! -d "$PREFIX/drive_c" ]; then
    timeout 600 wineboot --init >/dev/null 2>&1 || true
fi

WINE_PY="$PREFIX/drive_c/Python312/python.exe"
if [ ! -f "$WINE_PY" ]; then
    echo "==> Installing Python ${PYTHON_VERSION} into the prefix"
    wrun "$INSTALLER" /quiet InstallAllUsers=0 TargetDir=C:\\Python312 \
        Include_launcher=0 Include_test=0 Include_doc=0 Include_tcltk=0 \
        PrependPath=0 Shortcuts=0
fi

if [ ! -f "$WINE_PY" ]; then
    echo "error: the Windows Python was not installed into $PREFIX" >&2
    exit 1
fi

: > "$LOG"

# A crash inside Wine must not open a debugger and wait for input.
wine reg add 'HKCU\Software\Wine\WineDbg' /v ShowCrashDialog /d 0 /f >/dev/null 2>&1 || true

# A Windows interpreter cannot read a Linux path, so the paths that the
# Windows Python has to open are translated with winepath.
WINE_REQUIREMENTS="$(winepath -w "$REQUIREMENTS")"
WINE_VENV="$(winepath -w "$VENV")"

if [ ! -f "$VENV/Scripts/python.exe" ]; then
    echo "==> Creating the Windows virtual environment"
    wrun "$WINE_PY" -m venv "$WINE_VENV"
fi

VENV_PY="$VENV/Scripts/python.exe"

# Wine 9 has no CopyFile2, which CPython's shutil.copyfile calls. Without
# this shim pip aborts while it copies files, so the shim is installed before
# anything is installed into the environment.
SHIM_SOURCE="$REPO/packaging/windows/wine_sitecustomize.py"
SHIM_TARGET="$VENV/Lib/site-packages/sitecustomize.py"
echo "==> Installing the Wine compatibility shim"
cp -f "$SHIM_SOURCE" "$SHIM_TARGET"

# The pip that comes with the interpreter is used as it is: upgrading pip
# under Wine removes files while it is running, which is not reliable there.
echo "==> Installing the pinned build requirements"
wrun "$VENV_PY" -m pip install --only-binary :all: -r "$WINE_REQUIREMENTS"

echo "==> Installed packages"
wrun "$VENV_PY" -m pip list
