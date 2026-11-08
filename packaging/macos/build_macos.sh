#!/usr/bin/env bash
# Build PDF Studio.app, pdfstudio.dmg, and pdfstudio.pkg on macOS.
#
# Requirements:
#   * Python 3.11+ with project dependencies and PyInstaller in .venv
#   * Xcode command-line tools (codesign, hdiutil, pkgbuild, productbuild)
#
# Signing is optional for local testing. For distribution, set:
#   PDFSTUDIO_CODESIGN_IDENTITY="Developer ID Application: ..."
#   PDFSTUDIO_INSTALLER_IDENTITY="Developer ID Installer: ..."
# and optionally:
#   PDFSTUDIO_NOTARY_PROFILE="notarytool keychain profile"
# Without these, the build is ad-hoc signed and is not a substitute for Apple
# notarization or Gatekeeper approval.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

PYTHON="$ROOT/.venv/bin/python"
VERSION="$("$PYTHON" -c 'from pdf_studio import __version__; print(__version__)')"
APP="$ROOT/dist/PDF Studio.app"
DMG="$ROOT/dist/pdfstudio.dmg"
PKG="$ROOT/dist/pdfstudio.pkg"
STAGE="$ROOT/build/macos/dmg"

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "This script must run on macOS; PyInstaller cannot cross-build a macOS app." >&2
    exit 1
fi
if [[ ! -x "$PYTHON" ]]; then
    echo "Python venv not found at $PYTHON" >&2
    exit 1
fi

"$PYTHON" packaging/build_assets.py
rm -rf "$ROOT/build/pdfstudio" "$APP" "$STAGE" "$DMG" "$PKG"
mkdir -p "$ROOT/dist" "$STAGE"

"$PYTHON" -m PyInstaller --noconfirm --clean packaging/pdfstudio.spec
if [[ ! -d "$APP" ]]; then
    echo "PyInstaller did not produce $APP" >&2
    exit 1
fi

# Sign the executable and app bundle. Ad-hoc signing keeps local development
# bundles internally consistent but does not satisfy Gatekeeper for downloads.
IDENTITY="${PDFSTUDIO_CODESIGN_IDENTITY:-}"
if [[ -n "$IDENTITY" ]]; then
    codesign --force --deep --options runtime --timestamp --sign "$IDENTITY" "$APP"
    codesign --verify --deep --strict --verbose=2 "$APP"
else
    echo "warning: PDFSTUDIO_CODESIGN_IDENTITY is unset; using ad-hoc signing." >&2
    codesign --force --deep --sign - "$APP" >/dev/null
fi

# DMG with the conventional Applications shortcut.
ditto "$APP" "$STAGE/PDF Studio.app"
ln -s /Applications "$STAGE/Applications"
hdiutil create \
    -volname "PDF Studio" \
    -srcfolder "$STAGE" \
    -ov -format UDZO \
    "$DMG" >/dev/null

# A component package installs the same app into /Applications.
COMPONENT_PKG="$ROOT/build/macos/pdfstudio-component.pkg"
pkgbuild \
    --component "$APP" \
    --install-location "/Applications" \
    --identifier "com.pdfstudio.app" \
    --version "$VERSION" \
    "$COMPONENT_PKG" >/dev/null
productbuild --package "$COMPONENT_PKG" "$PKG" >/dev/null

INSTALLER_IDENTITY="${PDFSTUDIO_INSTALLER_IDENTITY:-}"
if [[ -n "$INSTALLER_IDENTITY" ]]; then
    productsign --sign "$INSTALLER_IDENTITY" "$PKG" "$PKG.signed"
    mv "$PKG.signed" "$PKG"
fi

if [[ -n "${PDFSTUDIO_NOTARY_PROFILE:-}" ]]; then
    if [[ -z "$IDENTITY" ]]; then
        echo "warning: notarization needs PDFSTUDIO_CODESIGN_IDENTITY; skipping." >&2
    else
        xcrun notarytool submit "$DMG" --keychain-profile "$PDFSTUDIO_NOTARY_PROFILE" --wait
        xcrun stapler staple "$DMG"
        xcrun notarytool submit "$PKG" --keychain-profile "$PDFSTUDIO_NOTARY_PROFILE" --wait
        xcrun stapler staple "$PKG"
    fi
fi

echo "Built: $DMG"
echo "Built: $PKG"
