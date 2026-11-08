#!/usr/bin/env python3
"""Generate installer and in-app brand assets from the designed logo.

The source artwork is intentionally kept at ``logo.png`` in the repository
root.  This script derives a square application icon from the document/seal
mark, then writes the platform formats used by the PyInstaller builds:

* PNG icons for Linux and runtime Qt windows
* a multi-resolution ICO for Windows executables and MSI shortcuts
* an ICNS bundle for macOS

Run from the repository root:

    .venv/bin/python packaging/build_assets.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "logo.png"
BRANDING = ROOT / "src" / "pdf_studio" / "assets" / "branding"
ASSETS = ROOT / "packaging" / "assets"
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


def main() -> None:
    if not SOURCE.exists():
        raise SystemExit(f"Logo not found: {SOURCE}")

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
    try:
        icon.save(
            ASSETS / "pdfstudio.icns",
            format="ICNS",
            sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)],
        )
    except (ValueError, OSError):
        # Pillow's ICNS writer is version-dependent. Keep the PNG fallback and
        # let the macOS build script use iconutil when it runs on a Mac.
        icon.save(ASSETS / "pdfstudio-1024.png", format="PNG")

    print(f"Brand assets written to {BRANDING} and {ASSETS}")


if __name__ == "__main__":
    main()
