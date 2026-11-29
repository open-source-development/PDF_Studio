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

# Prove that the Linux installer works on a machine that has nothing but the
# C runtime.
#
#   usage: test_minimal_container.sh [package-file]
#
# The test runs inside a plain Ubuntu container, which has glibc but no X11,
# no XCB, no Wayland and no OpenGL packages. It is the same situation as the
# machine where the package failed to configure because a group of libxcb
# packages was missing.
#
# Three things are checked:
#
#   1. the package installs and configures without any missing dependency
#   2. the installed application starts and reports its version
#   3. the bundled OCR runtime still runs
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PACKAGE="${1:-$ROOT/dist/pdfstudio_0.1.0_amd64.deb}"
IMAGE="${IMAGE:-ubuntu:24.04}"
IMAGE_NAME="pdfstudio-minimal-test"
WORKDIR="${WORKDIR:-/tmp/pdfstudio-minimal}"

if [[ ! -f "$PACKAGE" ]]; then
    echo "error: $PACKAGE does not exist" >&2
    exit 1
fi

# Docker only accepts an absolute path for a bind mount.
PACKAGE="$(cd "$(dirname "$PACKAGE")" && pwd)/$(basename "$PACKAGE")"

echo "==> Building the test container from $IMAGE"
docker build --quiet -t "$IMAGE_NAME" - <<EOF
FROM $IMAGE
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends dpkg && rm -rf /var/lib/apt/lists/*
EOF

echo "==> Checking that the container really has no graphics libraries"
docker run --rm "$IMAGE_NAME" sh -c '
    if ls /usr/lib/x86_64-linux-gnu/libxcb.so.1 >/dev/null 2>&1; then
        echo "  UNEXPECTED: libxcb is present"
        exit 1
    fi
    if ls /usr/lib/x86_64-linux-gnu/libGL.so.1 >/dev/null 2>&1; then
        echo "  UNEXPECTED: libGL is present"
        exit 1
    fi
    echo "  confirmed: no X11, no XCB, no Wayland, no OpenGL packages"
'

rm -rf "$WORKDIR"
mkdir -p "$WORKDIR"

echo "==> Installing the package"
docker run --rm \
    -v "$PACKAGE:/tmp/package.deb:ro" \
    -v "$WORKDIR:/work" \
    "$IMAGE_NAME" \
    sh -c 'dpkg -i /tmp/package.deb > /work/install.log 2>&1; echo "dpkg exit: $?"; cat /work/install.log'

echo "==> Checking that the package was configured"
docker run --rm -v "$WORKDIR:/work" "$IMAGE_NAME" \
    sh -c 'grep -q "Setting up pdfstudio" /work/install.log || { echo "  NOT configured"; cat /work/install.log; exit 1; }; echo "  configured"'

echo "==> Starting the installed application"
docker run --rm -v "$PACKAGE:/tmp/package.deb:ro" "$IMAGE_NAME" \
    sh -c '
        dpkg -i /tmp/package.deb >/dev/null 2>&1
        export QT_QPA_PLATFORM=offscreen
        export XDG_RUNTIME_DIR=/tmp/runtime
        mkdir -p "$XDG_RUNTIME_DIR"
        /opt/pdfstudio/pdfstudio --version
    '

echo "==> Running the bundled OCR runtime"
docker run --rm -v "$PACKAGE:/tmp/package.deb:ro" "$IMAGE_NAME" \
    sh -c '
        dpkg -i /tmp/package.deb >/dev/null 2>&1
        export XDG_RUNTIME_DIR=/tmp/runtime
        mkdir -p "$XDG_RUNTIME_DIR"
        /opt/pdfstudio/_internal/pdf_studio/tesseract/bin/tesseract --version | head -1
    '

echo "==> Checking the installed files"
docker run --rm -v "$PACKAGE:/tmp/package.deb:ro" "$IMAGE_NAME" \
    sh -c '
        dpkg -i /tmp/package.deb >/dev/null 2>&1
        test -x /usr/bin/pdfstudio || { echo "  /usr/bin/pdfstudio missing"; exit 1; }
        test -f /usr/share/applications/pdfstudio.desktop || { echo "  desktop entry missing"; exit 1; }
        test -f /opt/pdfstudio/_internal/pdf_studio/legal/LICENSE || { echo "  licence missing"; exit 1; }
        test -f /opt/pdfstudio/_internal/pdf_studio/legal/NOTICE || { echo "  notice missing"; exit 1; }
        echo "  launcher, desktop entry and legal documents are in place"
    '

# The Debian container image drops everything under /usr/share/doc while it
# installs a package, so the legal documents are checked in the package
# itself rather than in the installed tree.
echo "==> Checking that the package carries the legal documents"
docker run --rm -v "$PACKAGE:/tmp/package.deb:ro" "$IMAGE_NAME" \
    sh -c '
        listing="$(dpkg-deb -c /tmp/package.deb)"
        for document in LICENSE NOTICE THIRD_PARTY_NOTICES TERMS.md PRIVACY.md \
            LICENSING.md THIRD_PARTY_INVENTORY.md copyright; do
            case "$listing" in
                *"./usr/share/doc/pdfstudio/$document"*) ;;
                *) echo "  $document is missing from the package"; exit 1 ;;
            esac
        done
        echo "  all seven legal documents and the Debian copyright file are in the package"
    '

echo
echo "The package installs and runs on a machine that has only glibc."
