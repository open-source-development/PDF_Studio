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

# Build the PDF Studio installers for Ubuntu/Debian x86_64 from this Linux
# host.
#
# Three artifacts are produced:
#
#   * a Debian package that installs into /opt/pdfstudio
#   * a portable XZ archive that is unpacked and run without root
#   * the same bundle as a GZIP archive, for a machine without the XZ tool
#
# All of them carry every library the application needs, so they work on a
# machine that has nothing but the C runtime.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

# The interpreter and PyInstaller come from the virtual environment by
# default, and can be pointed at environment-specific ones (a different
# venv path, or a system Python) so the same script builds everywhere.
PYTHON="${PDFSTUDIO_PYTHON:-$ROOT/.venv/bin/python}"
PYINSTALLER="${PDFSTUDIO_PYINSTALLER:-$ROOT/.venv/bin/pyinstaller}"
VERSION="$("$PYTHON" -c 'from pdf_studio import __version__; print(__version__)')"
ARCH="$(dpkg --print-architecture)"
PKGROOT="$ROOT/build/deb/pdfstudio"
DIST="$ROOT/dist"
ARTIFACT="$DIST/pdfstudio_${VERSION}_${ARCH}.deb"

# The Linux bundle carries the native Tesseract tree from this staging
# directory. It is kept outside the frozen application until the build so
# that the repository does not contain a second copy of the runtime.
TESSERACT_STAGE="${PDFSTUDIO_TESSERACT_STAGE:-$ROOT/packaging/tesseract/stage}"
TESSERACT_VERSION="5.5.1"

# patchelf rewrites the run paths of every bundled ELF so that the libraries
# are found next to the executable instead of only next to their build tree.
PATCHELF="${PATCHELF:-$(command -v patchelf || true)}"

if [[ ! -x "$PYINSTALLER" ]]; then
    echo "PyInstaller is missing. Run: .venv/bin/pip install pyinstaller" >&2
    exit 1
fi
if [[ "$ARCH" != "amd64" ]]; then
    echo "This build script currently targets Ubuntu/Debian amd64; found $ARCH." >&2
    exit 1
fi

# The brand assets are committed, and a different Pillow version writes
# different PNG bytes, so the build reuses the committed files.
"$PYTHON" packaging/build_assets.py --only-if-changed

# The OCR runtime is part of what the installer promises. When the staging
# directory is missing, the runtime is built from the pinned upstream source,
# so a fresh checkout produces a complete installer instead of one that
# silently falls back to a system Tesseract.
if [[ ! -d "$TESSERACT_STAGE" ]]; then
    echo "==> Building the bundled Tesseract runtime"
    TESSERACT_SOURCE="$("$ROOT/packaging/tesseract/fetch_tesseract_source.sh" \
        "$TESSERACT_VERSION" "$ROOT/tesseract-ocr-tesseract-$TESSERACT_VERSION")"
    "$ROOT/packaging/tesseract/build_tesseract.sh" \
        --source "$TESSERACT_SOURCE" \
        --output "$TESSERACT_STAGE" \
        --static
fi

rm -rf "$ROOT/build/pdfstudio" "$ROOT/dist/pdfstudio" "$PKGROOT"
mkdir -p "$DIST"

"$PYINSTALLER" --noconfirm --clean packaging/pdfstudio.spec

if [[ ! -x "$ROOT/dist/pdfstudio/pdfstudio" ]]; then
    echo "PyInstaller did not produce dist/pdfstudio/pdfstudio" >&2
    exit 1
fi

# Stage the native Tesseract tree in the frozen application's content root.
# PyInstaller 6 uses _internal; the fallback keeps compatibility with older
# one-directory builds where sys._MEIPASS is the application directory.
if [[ -d "$TESSERACT_STAGE" ]]; then
    if [[ -d "$ROOT/dist/pdfstudio/_internal" ]]; then
        CONTENT_ROOT="$ROOT/dist/pdfstudio/_internal"
    else
        CONTENT_ROOT="$ROOT/dist/pdfstudio"
    fi
    BUNDLED_TESSERACT="$CONTENT_ROOT/pdf_studio/tesseract"
    rm -rf "$BUNDLED_TESSERACT"
    mkdir -p "$BUNDLED_TESSERACT"
    cp -a "$TESSERACT_STAGE/." "$BUNDLED_TESSERACT/"
    chmod 755 "$BUNDLED_TESSERACT/bin/tesseract"
    echo "==> Bundled the Tesseract runtime from $TESSERACT_STAGE"
else
    echo "error: the Tesseract stage is missing at $TESSERACT_STAGE." >&2
    exit 1
fi

# PyInstaller leaves the operating system's own graphics libraries alone, so
# the bundle would only start on a machine that happens to have them
# installed. They are copied into the bundle and every file in it is given a
# run path that finds them, which is what makes the installer portable.
echo "==> Bundling the system libraries"
if [[ -n "$PATCHELF" ]]; then
    "$PYTHON" "$ROOT/packaging/linux/bundle_system_libs.py" \
        "$ROOT/dist/pdfstudio" \
        --patchelf "$PATCHELF"
else
    echo "warning: patchelf is missing; run apt-get install patchelf." >&2
fi

mkdir -p \
    "$PKGROOT/DEBIAN" \
    "$PKGROOT/opt/pdfstudio" \
    "$PKGROOT/usr/bin" \
    "$PKGROOT/usr/share/applications" \
    "$PKGROOT/usr/share/icons/hicolor" \
    "$PKGROOT/usr/share/pixmaps" \
    "$PKGROOT/usr/share/metainfo" \
    "$PKGROOT/usr/share/doc/pdfstudio"

cp -a "$ROOT/dist/pdfstudio/." "$PKGROOT/opt/pdfstudio/"
chmod 755 "$PKGROOT/opt/pdfstudio/pdfstudio"
ln -s /opt/pdfstudio/pdfstudio "$PKGROOT/usr/bin/pdfstudio"

install -Dm644 packaging/linux/pdfstudio.desktop \
    "$PKGROOT/usr/share/applications/pdfstudio.desktop"
install -Dm644 packaging/linux/com.pdfstudio.app.metainfo.xml \
    "$PKGROOT/usr/share/metainfo/com.pdfstudio.app.metainfo.xml"
install -Dm644 packaging/linux/copyright \
    "$PKGROOT/usr/share/doc/pdfstudio/copyright"
install -Dm644 packaging/assets/pdfstudio.png \
    "$PKGROOT/usr/share/pixmaps/pdfstudio.png"
cp -a packaging/assets/icons/hicolor/. "$PKGROOT/usr/share/icons/hicolor/"

# The licence, the copyright notice and the third-party notices have to reach
# every recipient of the object code. AGPL-3.0 section 4 requires the licence
# to travel with every copy, and section 6 requires the Corresponding Source
# offer - which is the NOTICE file - to be given to every recipient. The
# Apache-2.0, LGPL-3.0 and BSD components require their own notices too, so
# the whole set is installed in the Debian documentation directory as well as
# inside the application bundle.
for legal_doc in LICENSE NOTICE THIRD_PARTY_NOTICES; do
    install -Dm644 "$ROOT/$legal_doc" \
        "$PKGROOT/usr/share/doc/pdfstudio/$legal_doc"
done
for legal_doc in TERMS.md PRIVACY.md LICENSING.md THIRD_PARTY_INVENTORY.md; do
    install -Dm644 "$ROOT/docs/$legal_doc" \
        "$PKGROOT/usr/share/doc/pdfstudio/$legal_doc"
done

INSTALLED_SIZE="$(du -sk "$PKGROOT/opt/pdfstudio" | awk '{print $1}')"

# The bundle carries every library it needs apart from the C runtime. The
# graphics dispatchers are inside the bundle as well, and the operating
# system's own copy is used when it has one, so the package works on a
# machine that has nothing but glibc.
#
# The dependency list is deliberately short. A package that demands the XCB
# or the Wayland libraries cannot be installed on a minimal system without
# first installing a pile of other packages, which is exactly the problem
# this package is meant to avoid.
cat > "$PKGROOT/DEBIAN/control" <<EOF
Package: pdfstudio
Version: ${VERSION}
Section: office
Priority: optional
Architecture: ${ARCH}
Maintainer: Sandeep Lohani <osdev.admin@gmail.com>
Installed-Size: ${INSTALLED_SIZE}
Depends: libc6 (>= 2.35)
Suggests: libreoffice
Description: PDF Studio - local-first PDF workspace
 Read, edit, organize, sign, OCR, redact, compare, merge, split and protect
 PDF documents. Includes bundled RapidOCR models and ONNX Runtime, a bundled
 Tesseract OCR runtime and English language data, Office/HTML export libraries,
 and visual signature support. LibreOffice is an optional enhancement.
EOF

cat > "$PKGROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q /usr/share/icons/hicolor || true
fi
if command -v update-mime-database >/dev/null 2>&1; then
    update-mime-database /usr/share/mime || true
fi
exit 0
EOF

cat > "$PKGROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q /usr/share/icons/hicolor || true
fi
exit 0
EOF

chmod 755 "$PKGROOT/DEBIAN/postinst" "$PKGROOT/DEBIAN/postrm"

fakeroot dpkg-deb --build --root-owner-group "$PKGROOT" "$ARTIFACT"
cp "$ARTIFACT" "$DIST/pdfstudio.deb"

# Gate the build on the self-containment check. A package that is missing the
# Python runtime, the OCR models or the Tesseract runtime would still install
# cleanly, so the files are inspected before the installer is published.
"$PYTHON" "$ROOT/packaging/verify_bundle.py" \
    "$ROOT/dist/pdfstudio" \
    --smoke-test --require-tesseract

# The portable archive is the same bundle without a package manager. It is
# unpacked and run from wherever the user puts it, which is the only option
# on a machine that does not allow installing packages.
#
# Two compressions are produced. XZ compresses the binary payload noticeably
# better, so the release page points at it; GZIP is kept as well, because a
# minimal system image does not necessarily carry the XZ decompressor and
# cannot open a .tar.xz without one.
PORTABLE_DIR="$ROOT/build/portable/pdfstudio"
rm -rf "$ROOT/build/portable"
mkdir -p "$PORTABLE_DIR"
cp -a "$ROOT/dist/pdfstudio/." "$PORTABLE_DIR/"
install -Dm755 packaging/linux/run-portable.sh "$PORTABLE_DIR/run.sh"
install -Dm644 packaging/linux/PORTABLE-README.txt "$PORTABLE_DIR/README.txt"
tar -cJf "$DIST/pdfstudio_${VERSION}_${ARCH}.tar.xz" -C "$ROOT/build/portable" pdfstudio
tar -czf "$DIST/pdfstudio_${VERSION}_${ARCH}.tar.gz" -C "$ROOT/build/portable" pdfstudio
cp "$DIST/pdfstudio_${VERSION}_${ARCH}.tar.xz" "$DIST/pdfstudio.tar.xz"
cp "$DIST/pdfstudio_${VERSION}_${ARCH}.tar.gz" "$DIST/pdfstudio.tar.gz"

"$PYTHON" "$ROOT/packaging/write_checksums.py"

echo "Built: $ARTIFACT"
echo "Alias: $DIST/pdfstudio.deb"
echo "Install: sudo apt install ./dist/pdfstudio.deb"
echo "Built: $DIST/pdfstudio_${VERSION}_${ARCH}.tar.xz"
echo "Alias: $DIST/pdfstudio.tar.xz"
echo "Built: $DIST/pdfstudio_${VERSION}_${ARCH}.tar.gz"
echo "Alias: $DIST/pdfstudio.tar.gz"
echo "Portable install: tar -xJf pdfstudio.tar.xz && ./pdfstudio/run.sh"
