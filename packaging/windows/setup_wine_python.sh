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
#   usage: setup_wine_python.sh <wine-prefix> [python-archive]
#
# The script unpacks a 64-bit Windows Python into the prefix and creates the
# .venv-windows virtual environment with the pinned build requirements.
#
# The interpreter comes from the embeddable python.org archive rather than the
# installer. The installer cannot run under Wine: it needs a Windows
# Installer session and a progress window that Wine does not provide, and it
# exits with status 126 without installing anything. The archive is a plain
# zip of the same interpreter, so it unpacks and runs unchanged.
#
# The archive is downloaded from python.org when it is not supplied.
set -euo pipefail

PREFIX="${1:?wine prefix}"
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PYTHON_VERSION="${PYTHON_VERSION:-3.12.10}"
ARCHIVE="${2:-${PDFSTUDIO_WINE_PYTHON_ARCHIVE:-${TMPDIR:-/tmp}/python-${PYTHON_VERSION}-embed-amd64.zip}}"

REQUIREMENTS="$REPO/packaging/windows/requirements-build.txt"
SHIM_SOURCE="$REPO/packaging/windows/wine_sitecustomize.py"
VENV="$REPO/.venv-windows"
PYROOT="$PREFIX/drive_c/Python312"

# get-pip.py bootstraps pip into an interpreter that has none. The embeddable
# package ships without pip, and the installer would normally provide it.
GET_PIP="${PDFSTUDIO_WINE_GET_PIP:-${TMPDIR:-/tmp}/get-pip.py}"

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

if [ ! -f "$ARCHIVE" ]; then
    echo "==> Downloading Python ${PYTHON_VERSION} (embeddable)"
    mkdir -p "$(dirname "$ARCHIVE")"
    curl -fsSL -o "$ARCHIVE" \
        "https://www.python.org/ftp/python/${PYTHON_VERSION}/python-${PYTHON_VERSION}-embed-amd64.zip"
fi

if [ ! -f "$GET_PIP" ]; then
    echo "==> Downloading get-pip.py"
    mkdir -p "$(dirname "$GET_PIP")"
    curl -fsSL -o "$GET_PIP" "https://bootstrap.pypa.io/get-pip.py"
fi

echo "==> Creating the Wine prefix"
# An existing prefix is left alone: wineboot blocks when another Wine
# process still holds the prefix, and the prefix is already usable.
if [ ! -d "$PREFIX/drive_c" ]; then
    timeout 600 wineboot --init >/dev/null 2>&1 || true
fi

if [ ! -f "$PYROOT/python.exe" ]; then
    echo "==> Unpacking Python ${PYTHON_VERSION} into the prefix"
    mkdir -p "$PYROOT"
    unzip -oq "$ARCHIVE" -d "$PYROOT"
fi

if [ ! -f "$PYROOT/python.exe" ]; then
    echo "error: the Windows Python was not unpacked into $PYROOT" >&2
    exit 1
fi

: > "$LOG"

# A crash inside Wine must not open a debugger and wait for input.
wine reg add 'HKCU\Software\Wine\WineDbg' /v ShowCrashDialog /d 0 /f >/dev/null 2>&1 || true

# The embeddable package has no pip and no site-packages of its own: a file
# called python312._pth next to the executable replaces the usual path search,
# and it keeps the site directory out of the result. Two entries are added,
# one for the private packages that the build installs and one for the standard
# library that is already in the archive, and "import site" turns the site
# machinery back on. Without that line pip and the build requirements are
# invisible to the interpreter.
#
# The paths in the file are Windows paths, because the interpreter reads it.
PYTHON_TAG="$(printf '%s' "$PYTHON_VERSION" | cut -d. -f1,2 | tr -d '.')"
PTH="$PYROOT/python${PYTHON_TAG}._pth"
cat > "$PTH" <<EOF
python${PYTHON_TAG}.zip
C:\\Python312
C:\\Python312\\Lib
C:\\Python312\\Lib\\site-packages
import site
EOF

# Wine 9 has no CopyFile2, which CPython's shutil.copyfile calls for every
# file that is not empty. The call aborts the process instead of raising an
# exception, which breaks pip and virtualenv, so the shim is installed in the
# base interpreter before anything is installed anywhere.
echo "==> Installing the Wine compatibility shim"
mkdir -p "$PYROOT/Lib/site-packages"
cp -f "$SHIM_SOURCE" "$PYROOT/Lib/site-packages/sitecustomize.py"

# The pip that comes with the interpreter is used as it is: upgrading pip
# under Wine removes files while it is running, which is not reliable there.
if [ ! -f "$PYROOT/Lib/site-packages/pip/__init__.py" ]; then
    echo "==> Bootstrapping pip into the interpreter"
    wrun "$PYROOT/python.exe" "$GET_PIP"
fi

echo "==> pip in the interpreter"
wrun "$PYROOT/python.exe" -m pip --version

# A Windows interpreter cannot read a Linux path, so the paths that the
# Windows Python has to open are translated with winepath.
WINE_VENV="$(winepath -w "$VENV")"

if [ ! -f "$VENV/Scripts/python.exe" ]; then
    echo "==> Creating the Windows virtual environment"
    # The embeddable package has no venv module: it does not ship ensurepip,
    # and a virtual environment it created would have no pip. virtualenv
    # seeds the environment with its own bundled pip, so it works with this
    # interpreter.
    wrun "$PYROOT/python.exe" -m pip install --only-binary :all: virtualenv
    wrun "$PYROOT/python.exe" -m virtualenv "$WINE_VENV"
fi

VENV_PY="$VENV/Scripts/python.exe"

if [ ! -f "$VENV_PY" ]; then
    echo "error: the Windows virtual environment was not created at $VENV" >&2
    exit 1
fi

# virtualenv copies the executable but not the linked DLLs that live next to
# it, so the environment is not usable until the interpreter runtime is
# copied in as well.
for dll in "python${PYTHON_TAG}.dll" python3.dll vcruntime140.dll vcruntime140_1.dll; do
    if [ -f "$PYROOT/$dll" ]; then
        cp -f "$PYROOT/$dll" "$VENV/Scripts/"
    fi
done

# The embeddable executable reads its path configuration from a ._pth file
# next to it and ignores the virtual environment's pyvenv.cfg, so the virtual
# environment needs its own ._pth that names the standard library in the
# base installation and its own site-packages directory.
cat > "$VENV/Scripts/python${PYTHON_TAG}._pth" <<EOF
C:\\Python312\\python${PYTHON_TAG}.zip
C:\\Python312
C:\\Python312\\Lib
$(printf '%s' "$WINE_VENV" | sed 's/\\/\\\\/g')\\Lib\\site-packages
import site
EOF

echo "==> Installing the Wine compatibility shim in the virtual environment"
mkdir -p "$VENV/Lib/site-packages"
cp -f "$SHIM_SOURCE" "$VENV/Lib/site-packages/sitecustomize.py"

WINE_REQUIREMENTS="$(winepath -w "$REQUIREMENTS")"

echo "==> Installing the pinned build requirements"
wrun "$VENV_PY" -m pip install --only-binary :all: -r "$WINE_REQUIREMENTS"

echo "==> Installed packages"
wrun "$VENV_PY" -m pip list
