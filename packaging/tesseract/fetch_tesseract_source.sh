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

# Download and unpack the Tesseract source tree that the bundled OCR runtime
# is built from.
#
#   usage: fetch_tesseract_source.sh [VERSION] [TARGET]
#
# The source tree is not part of the repository: it is a large upstream
# release, and every installer has to be built from the same, pinned version.
# This script therefore downloads the tagged release archive, verifies that it
# really is the version that was asked for and unpacks it.
#
# The directory of the unpacked tree is printed on standard output, so the
# caller can use it like this:
#
#   source="$(packaging/tesseract/fetch_tesseract_source.sh 5.5.1)"
set -euo pipefail

VERSION="${1:-5.5.1}"
TARGET="${2:-$PWD/tesseract-ocr-tesseract-$VERSION}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd -P)"
ARCHIVE_DIR="$REPO_ROOT/build/tesseract-source"
ARCHIVE="$ARCHIVE_DIR/tesseract-$VERSION.tar.gz"
URL="https://github.com/tesseract-ocr/tesseract/archive/refs/tags/$VERSION.tar.gz"

fail() {
    echo "error: $*" >&2
    exit 1
}

have() { command -v "$1" >/dev/null 2>&1; }

# The tree is unpacked under a name that carries the version, so a stale
# directory of another version is never mistaken for the right one.
UNPACKED="$ARCHIVE_DIR/tesseract-$VERSION"

if [[ -d "$UNPACKED" && -f "$UNPACKED/VERSION" ]]; then
    FOUND="$(tr -d '[:space:]' < "$UNPACKED/VERSION")"
    [[ "$FOUND" == "$VERSION" ]] || fail \
        "the unpacked tree in $UNPACKED is version $FOUND, expected $VERSION"
else
    mkdir -p "$ARCHIVE_DIR"
    if [[ ! -s "$ARCHIVE" ]]; then
        if have curl; then
            curl --fail --location --retry 3 --output "$ARCHIVE" "$URL"
        elif have wget; then
            wget -O "$ARCHIVE" "$URL"
        else
            fail "curl or wget is required to download $URL"
        fi
    fi
    rm -rf "$UNPACKED"
    tar -xzf "$ARCHIVE" -C "$ARCHIVE_DIR"
    [[ -d "$UNPACKED" ]] || fail "the archive did not contain the $UNPACKED directory"
fi

[[ -f "$UNPACKED/VERSION" ]] || fail "$UNPACKED/VERSION is missing"
FOUND="$(tr -d '[:space:]' < "$UNPACKED/VERSION")"
[[ "$FOUND" == "$VERSION" ]] || fail \
    "the source tree is version $FOUND, expected $VERSION"
[[ -f "$UNPACKED/CMakeLists.txt" ]] || fail "$UNPACKED does not look like a Tesseract tree"

# The caller asks for a specific directory, so the tree is moved there. A
# directory that already holds the right tree is kept.
if [[ "$TARGET" != "$UNPACKED" ]]; then
    if [[ -d "$TARGET" && -f "$TARGET/VERSION" \
        && "$(tr -d '[:space:]' < "$TARGET/VERSION")" == "$VERSION" ]]; then
        UNPACKED="$TARGET"
    else
        mkdir -p "$(dirname "$TARGET")"
        rm -rf "$TARGET"
        cp -a "$UNPACKED" "$TARGET"
    fi
fi

echo "$TARGET"
