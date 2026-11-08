#!/usr/bin/env bash
# Build pdfstudio.deb for Ubuntu/Debian x86_64 from this Linux host.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
PYINSTALLER="$ROOT/.venv/bin/pyinstaller"
VERSION="$("$PYTHON" -c 'from pdf_studio import __version__; print(__version__)')"
ARCH="$(dpkg --print-architecture)"
PKGROOT="$ROOT/build/deb/pdfstudio"
DIST="$ROOT/dist"
ARTIFACT="$DIST/pdfstudio_${VERSION}_${ARCH}.deb"

if [[ ! -x "$PYINSTALLER" ]]; then
    echo "PyInstaller is missing. Run: .venv/bin/pip install pyinstaller" >&2
    exit 1
fi
if [[ "$ARCH" != "amd64" ]]; then
    echo "This build script currently targets Ubuntu/Debian amd64; found $ARCH." >&2
    exit 1
fi

"$PYTHON" packaging/build_assets.py
rm -rf "$ROOT/build/pdfstudio" "$ROOT/dist/pdfstudio" "$PKGROOT"
mkdir -p "$DIST"

"$PYINSTALLER" --noconfirm --clean packaging/pdfstudio.spec

if [[ ! -x "$ROOT/dist/pdfstudio/pdfstudio" ]]; then
    echo "PyInstaller did not produce dist/pdfstudio/pdfstudio" >&2
    exit 1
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

INSTALLED_SIZE="$(du -sk "$PKGROOT/opt/pdfstudio" | awk '{print $1}')"

cat > "$PKGROOT/DEBIAN/control" <<EOF
Package: pdfstudio
Version: ${VERSION}
Section: office
Priority: optional
Architecture: ${ARCH}
Maintainer: Sandeep Lohani <sandeep@localhost>
Installed-Size: ${INSTALLED_SIZE}
Depends: libc6, libgcc-s1, libstdc++6, libgl1, libegl1, libfontconfig1, libfreetype6, libdbus-1-3, libnss3, libxkbcommon0, libxkbcommon-x11-0, libxcb1, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-sync1, libxcb-xfixes0, libxcb-xkb1, libxcb-xinerama0
Suggests: tesseract-ocr, tesseract-ocr-eng, libreoffice
Description: PDF Studio - local-first PDF workspace
 Read, edit, organize, sign, OCR, redact, compare, merge, split and protect
 PDF documents. Includes bundled RapidOCR models and ONNX Runtime, Office/HTML
 export libraries, and visual signature support. Tesseract and LibreOffice are
 optional enhancements; neither is required to launch the application or use
 the bundled OCR.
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

echo "Built: $ARTIFACT"
echo "Alias: $DIST/pdfstudio.deb"
echo "Install: sudo apt install ./dist/pdfstudio.deb"
