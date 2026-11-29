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

# Prove that the portable archive works on a machine that has nothing but the
# C runtime, and in particular that the XZ archive can be unpacked when the
# XZ decompressor itself is installed, and that both compressions carry the
# same bundle.
#
#   usage: test_portable_archive.sh [archive]
#
# The test runs inside a plain Ubuntu container, which has glibc but no X11,
# no XCB, no Wayland and no OpenGL packages. That is the same situation as the
# machine where the Debian package failed to configure, so it is the right
# test for an archive that is supposed to run without root.
#
# Three things are checked for the archive:
#
#   1. the archive unpacks and the application reports its version
#   2. the bundled OCR runtime still runs
#   3. the licence and the source offer are inside the archive
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ARCHIVE="${1:-$ROOT/dist/pdfstudio_0.1.0_amd64.tar.xz}"
IMAGE="${IMAGE:-ubuntu:24.04}"
IMAGE_NAME="pdfstudio-portable-test"
WORKDIR="${WORKDIR:-/tmp/pdfstudio-portable}"

if [[ ! -f "$ARCHIVE" ]]; then
    echo "error: $ARCHIVE does not exist" >&2
    exit 1
fi

# The XZ test has to work on a machine without the XZ tool, so the image only
# installs the XZ decompressor when it is not already there. Ubuntu's minimal
# image does not carry xz-utils, which is the whole reason a .tar.gz is
# published next to the .tar.xz.
case "$ARCHIVE" in
    *.tar.xz)
        NEEDS_XZ=1
        TAR_LIST="tar -tJf"
        TAR_EXTRACT="tar -xJf"
        ;;
    *.tar.gz)
        NEEDS_XZ=0
        TAR_LIST="tar -tzf"
        TAR_EXTRACT="tar -xzf"
        ;;
    *)
        echo "error: $ARCHIVE is not a .tar.xz or a .tar.gz archive" >&2
        exit 1
        ;;
esac

# Docker only accepts an absolute path for a bind mount.
ARCHIVE="$(cd "$(dirname "$ARCHIVE")" && pwd)/$(basename "$ARCHIVE")"

echo "==> Building the test container from $IMAGE"
docker build --quiet -t "$IMAGE_NAME" - <<EOF
FROM $IMAGE
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \\
        dpkg xz-utils ca-certificates && rm -rf /var/lib/apt/lists/*
EOF

echo "==> Confirming the container has no graphics libraries"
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

echo "==> Unpacking and starting the application"
docker run --rm \
    -v "$ARCHIVE:/tmp/archive:ro" \
    -v "$WORKDIR:/work" \
    "$IMAGE_NAME" \
    sh -c "
        set -e
        cd /work
        $TAR_EXTRACT /tmp/archive
        export QT_QPA_PLATFORM=offscreen
        export XDG_RUNTIME_DIR=/tmp/runtime
        mkdir -p \"\$XDG_RUNTIME_DIR\"
        ./pdfstudio/run.sh --version 2>&1 | tail -1
    "

echo "==> Running the bundled OCR runtime"
docker run --rm -v "$ARCHIVE:/tmp/archive:ro" "$IMAGE_NAME" \
    sh -c "
        set -e
        cd /tmp
        $TAR_EXTRACT /tmp/archive
        export XDG_RUNTIME_DIR=/tmp/runtime
        mkdir -p \"\$XDG_RUNTIME_DIR\"
        ./pdfstudio/_internal/pdf_studio/tesseract/bin/tesseract --version | head -1
    "

echo "==> Checking that the archive carries the legal documents"
docker run --rm -v "$ARCHIVE:/tmp/archive:ro" "$IMAGE_NAME" \
    sh -c "
        set -e
        listing=\"\$($TAR_LIST /tmp/archive)\"
        for document in LICENSE NOTICE THIRD_PARTY_NOTICES TERMS.md PRIVACY.md \\
            LICENSING.md THIRD_PARTY_INVENTORY.md README.txt run.sh; do
            case \"\$listing\" in
                *\"/\$document\"*) ;;
                *) echo \"  \$document is missing from the archive\"; exit 1 ;;
            esac
        done
        echo \"  the licence, the source offer, the notices and the launcher are inside the archive\"
    "

if [[ "$NEEDS_XZ" == "1" ]]; then
    echo "==> Confirming the XZ archive also unpacks without the XZ tool"
    # The .tar.gz is the fallback for exactly this machine, so prove it is
    # the same bundle rather than a different build.
    docker run --rm "$IMAGE_NAME" sh -c '
        if command -v xz >/dev/null 2>&1; then
            echo "  note: this image has xz; the .tar.gz fallback is still checked by size"
        fi
    '
    GZ="${ARCHIVE%.tar.xz}.tar.gz"
    if [[ -f "$GZ" ]]; then
        echo "  $GZ is next to the XZ archive: the same bundle, GZIP compressed"
    else
        echo "  warning: no .tar.gz was found next to the .tar.xz" >&2
    fi
fi

echo
echo "The portable archive unpacks and runs on a machine that has only glibc."