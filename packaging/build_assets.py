#!/usr/bin/env python3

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

"""Generate installer and in-app brand assets from the designed logo.

The source artwork is intentionally kept at ``logo.png`` in the repository
root.  This script derives a square application icon from the document/seal
mark, then writes the platform formats used by the PyInstaller builds:

* PNG icons for Linux and runtime Qt windows
* a multi-resolution ICO for Windows executables and MSI shortcuts
* an ICNS bundle for macOS

The generated files are committed, because they are part of the application
and not a build output.  A different Pillow or zlib version writes slightly
different PNG bytes, so a build must not regenerate them: every platform has
to ship the same bytes as the repository, and a build must not change the
working tree.  The ``--only-if-changed`` switch therefore regenerates the
assets only when ``logo.png`` changed or an output is missing, and the digest
of the logo is recorded in ``packaging/assets/logo.sha256`` to decide that.

Run from the repository root:

    .venv/bin/python packaging/build_assets.py
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "logo.png"
BRANDING = ROOT / "src" / "pdf_studio" / "assets" / "branding"
ASSETS = ROOT / "packaging" / "assets"
MANIFEST = ASSETS / "logo.sha256"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)


def _square_icon(source: Image.Image) -> Image.Image:
    """Turn the left-hand logo mark into a square, rounded app icon.

    ``logo.png`` is a horizontal lock-up: the green document mark on the left
    and the wordmark on the right.  Desktop launchers should use the mark and
    display the application name separately, so we crop the mark and centre it
    on the logo's dark background.
    """
    # Crop the green document mark (not the wordmark), remove the logo's dark
    # rectangular backdrop, and centre the mark on a transparent square.
    card = source.convert("RGBA").crop((14, 23, 278, 355))
    card_mask = Image.new("L", card.size, 0)
    ImageDraw.Draw(card_mask).rounded_rectangle(
        (0, 0, card.width - 1, card.height - 1), radius=28, fill=255
    )
    card.putalpha(card_mask)

    size = 1024
    target_height = 960
    target_width = round(card.width * target_height / card.height)
    card = card.resize((target_width, target_height), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(
        card,
        ((size - target_width) // 2, (size - target_height) // 2),
    )
    return canvas


def _write_icns(icon: Image.Image) -> bool:
    """Write a multi-resolution .icns bundle and report whether it worked.

    Pillow's ICNS writer depends on the Pillow version and sometimes refuses
    the larger sizes. On macOS the ``iconutil`` tool can build the bundle
    from an iconset instead, which is what the platform itself uses.
    """

    try:
        icon.save(
            ASSETS / "pdfstudio.icns",
            format="ICNS",
            sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)],
        )
        return True
    except (ValueError, OSError):
        pass

    if sys.platform != "darwin":
        return False

    import shutil
    import subprocess
    import tempfile

    if shutil.which("iconutil") is None:
        return False

    with tempfile.TemporaryDirectory() as temporary:
        iconset = Path(temporary) / "pdfstudio.iconset"
        iconset.mkdir()
        for size in ICON_SIZES:
            resized = icon.resize((size, size), Image.Resampling.LANCZOS)
            resized.save(iconset / f"icon_{size}x{size}.png", format="PNG")
            doubled = icon.resize((size * 2, size * 2), Image.Resampling.LANCZOS)
            doubled.save(iconset / f"icon_{size}x{size}@2x.png", format="PNG")
        try:
            subprocess.run(
                ["iconutil", "-c", "icns", str(iconset), "-o", str(ASSETS / "pdfstudio.icns")],
                check=True,
                capture_output=True,
            )
        except (OSError, subprocess.SubprocessError):
            return False
    return (ASSETS / "pdfstudio.icns").is_file()


def _expected_outputs() -> list[Path]:
    """Return every file this script writes."""

    hicolor = ASSETS / "icons" / "hicolor"
    return [
        BRANDING / "app-icon.png",
        BRANDING / "logo.png",
        ASSETS / "logo.png",
        ASSETS / "pdfstudio.png",
        ASSETS / "pdfstudio.ico",
        ASSETS / "pdfstudio.icns",
        *[
            hicolor / f"{size}x{size}" / "apps" / "pdfstudio.png"
            for size in ICON_SIZES[:-1]
        ],
    ]


def _logo_digest() -> str:
    """Return the SHA-256 digest of the source artwork."""

    return hashlib.sha256(SOURCE.read_bytes()).hexdigest()


def _up_to_date() -> bool:
    """Report whether the committed assets match the current artwork."""

    if not MANIFEST.is_file():
        return False
    if MANIFEST.read_text(encoding="utf-8").strip() != _logo_digest():
        return False
    return all(path.is_file() for path in _expected_outputs())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate the PDF Studio brand assets."
    )
    parser.add_argument(
        "--only-if-changed",
        action="store_true",
        help=(
            "regenerate the assets only when logo.png changed or an output is "
            "missing; the build scripts use this so that a build never "
            "changes the committed files"
        ),
    )
    args = parser.parse_args(argv)

    if not SOURCE.exists():
        raise SystemExit(f"Logo not found: {SOURCE}")

    if args.only_if_changed and _up_to_date():
        print("The brand assets are up to date; nothing was written.")
        return 0

    for directory in (BRANDING, ASSETS, ASSETS / "icons"):
        directory.mkdir(parents=True, exist_ok=True)

    source = Image.open(SOURCE).convert("RGBA")
    icon = _square_icon(source)

    # Runtime assets used by the Qt window and the in-app header/About panel.
    icon.save(BRANDING / "app-icon.png", format="PNG")
    shutil.copy2(SOURCE, BRANDING / "logo.png")
    shutil.copy2(SOURCE, ASSETS / "logo.png")

    # Linux desktop icon and generic package artwork.
    icon.resize((512, 512), Image.Resampling.LANCZOS).save(ASSETS / "pdfstudio.png")

    hicolor = ASSETS / "icons" / "hicolor"
    for size in ICON_SIZES[:-1]:
        out = hicolor / f"{size}x{size}" / "apps" / "pdfstudio.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        icon.resize((size, size), Image.Resampling.LANCZOS).save(out)

    # Windows executable/shortcut icon.
    icon.save(
        ASSETS / "pdfstudio.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )

    # macOS application-bundle icon.
    if not _write_icns(icon):
        # Keep a PNG fallback so the build does not stop when the ICNS writer
        # is unavailable; the macOS build script reports the missing icon.
        icon.save(ASSETS / "pdfstudio-1024.png", format="PNG")
        print(
            "warning: the ICNS icon could not be written; "
            "packaging/assets/pdfstudio.icns is missing or stale."
        )

    MANIFEST.write_text(_logo_digest() + "\n", encoding="utf-8")

    print(f"Brand assets written to {BRANDING} and {ASSETS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
