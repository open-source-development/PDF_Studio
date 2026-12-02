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

# Build the Linux installers inside the jammy Docker container.
#
# Usage:
#   ./build_in_docker.sh
#
# The script assumes it runs INSIDE the container (docker build -t ... and then
# docker run -v $(pwd):/workspace ...). It sets up the environment and calls
# the regular build_deb.sh with the right overrides.

set -euo pipefail

echo "==> PDF Studio Linux build in jammy container"
echo "    glibc: $(ldd --version | head -1)"
echo "    Python: $(python3.12 --version)"

# The repository is mounted at /workspace
cd /workspace

# Use the container's Python 3.12
VENV="/workspace/.venv-jammy"
export PDFSTUDIO_PYTHON="$VENV/bin/python"
export PDFSTUDIO_PYINSTALLER="$VENV/bin/pyinstaller"

# Tesseract stage inside the container workspace (not the host's stage)
export PDFSTUDIO_TESSERACT_STAGE="/workspace/packaging/tesseract/stage-jammy"

# glibc floor for the verification check
export PDFSTUDIO_GLIBC_FLOOR="2.35"

# Create the virtual environment if it doesn't exist
if [[ ! -x "$VENV/bin/python" ]]; then
    echo "==> Creating virtual environment"
    rm -rf "$VENV"
    python3.12 -m venv "$VENV"
    "$VENV/bin/python" -m pip install --upgrade pip
    "$VENV/bin/python" -m pip install -e ".[dev]" pyinstaller
fi

# Install runtime packages (resolves t64 names for jammy)
echo "==> Installing runtime libraries"
apt-get update
apt-get install -y --no-install-recommends binutils
"$VENV/bin/python" packaging/ci/install_runtime_packages.py

# Build the Debian package
echo "==> Building the Debian package"
chmod +x packaging/linux/build_deb.sh packaging/build_assets.py packaging/ci/with_diagnostics.py
PDFSTUDIO_PYTHON="$PDFSTUDIO_PYTHON" \
PDFSTUDIO_PYINSTALLER="$PDFSTUDIO_PYINSTALLER" \
PDFSTUDIO_TESSERACT_STAGE="$PDFSTUDIO_TESSERACT_STAGE" \
PDFSTUDIO_GLIBC_FLOOR="$PDFSTUDIO_GLIBC_FLOOR" \
./packaging/linux/build_deb.sh

echo "==> Build complete"
echo "Artifacts in dist/:"
ls -la dist/ 2>/dev/null | head -20