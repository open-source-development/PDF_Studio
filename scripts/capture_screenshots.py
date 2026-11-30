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

"""Capture light and dark screenshots of the application for the README.

The pictures are not mock-ups: the real main window is rendered by Qt, so
they show the shipped theme, the shipped fonts and the shipped icons.

    python scripts/capture_screenshots.py

The output lands in ``docs/screenshots/``:

    home-light.png          home-dark.png
    document-light-*.png    document-dark-*.png
    organize-light-*.png    organize-dark-*.png
    form-light-*.png        form-dark-*.png
    hero-*.png

The pictures are rendered with Qt's offscreen plugin, which is not connected
to a window manager. Two runs therefore produce the same bytes, and the
pictures can be regenerated and checked on a build server. ``--native``
renders on the real display instead.

Nothing outside the output directory is touched: the application stores its
settings, recents and recovery copies under ``PDF_STUDIO_HOME``, and this
script points that at a throw-away directory for the duration of the run.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The application home has to be redirected before the application is
# imported, because the settings are read the first time they are used.
_STATE_HOME = Path(tempfile.mkdtemp(prefix="pdfstudio-screenshot-state-"))
os.environ["PDF_STUDIO_HOME"] = str(_STATE_HOME)

if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QEventLoop, QTimer, Qt, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pdf_studio import __version__  # noqa: E402
from pdf_studio.storage.recent import RecentStore  # noqa: E402
from pdf_studio.storage.recovery import RecoveryStore  # noqa: E402
from pdf_studio.storage.settings import Settings  # noqa: E402
from pdf_studio.theme import apply_theme  # noqa: E402
from pdf_studio.ui.main_window import MainWindow  # noqa: E402

DEFAULT_SAMPLE = ROOT / "samples" / "welcome.pdf"
DEFAULT_FORM = ROOT / "samples" / "project-form.pdf"
DEFAULT_SIZE = (1600, 1000)

# Set by main() before the window is built.
WINDOW_SIZE = DEFAULT_SIZE

# The recent documents shown on the home screen. The paths are fixed, so
# the picture does not depend on what was opened before.
RECENT_ENTRIES: list[tuple[Path, int]] = [
    (DEFAULT_SAMPLE, 5),
    (DEFAULT_FORM, 2),
    (ROOT / "samples" / "compare-before.pdf", 2),
]


def seed_recents(store: RecentStore, entries: list[tuple[Path, int]]) -> None:
    """Put a fixed list of recent documents into the store.

    The home screen shows the recent documents. Leaving the list empty would
    make the picture less useful, and the real timestamps would change with
    every run, so the entries are written with a fixed time.
    """

    store.clear()
    for path, pages in entries:
        if path.is_file():
            store.add(str(path), pages)
    # The list is sorted by the time, and the store writes the current time.
    # Fix it afterwards so the picture is the same on every run.
    rows = store._conn.execute(  # noqa: SLF001 - same package primitive
        "SELECT path FROM recent ORDER BY opened_at DESC"
    ).fetchall()
    for index, row in enumerate(rows):
        store._conn.execute(  # noqa: SLF001 - same package primitive
            "UPDATE recent SET opened_at = ? WHERE path = ?",
            (1_700_000_000 - index * 86_400, row["path"]),
        )
    store._conn.commit()  # noqa: SLF001 - same package primitive


def choose_platform(native: bool = False) -> str:
    """Pick the Qt platform plugin to render with.

    The offscreen plugin is the default. It paints the same widgets with the
    same fonts, but it is not connected to a window manager, so it cannot
    change the size of the window behind the script's back. That makes the
    pictures reproducible: running the script twice gives the same bytes,
    and the pictures in the repository can be checked on a build server.

    ``--native`` uses the real display instead. It looks the same, but the
    window manager and the platform decide the scrollbar width and the
    rounding of the page grid, so the bytes can differ from the offscreen
    render by a few pixels.
    """

    requested = os.environ.get("QT_QPA_PLATFORM")
    if requested:
        return requested
    if native:
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            return ""
        print("warning: no display found, falling back to the offscreen plugin")
    return "offscreen"


def hide_size_hint_warning() -> None:
    """Hide a message that the offscreen plugin repeats for every window.

    The offscreen platform cannot pass the size hints on to a window
    manager and says so once per window. The message carries no logging
    category, so the only way to remove it is to look at the text. Every
    other message is still printed, in the usual format.
    """

    def handler(mode, context, message):  # noqa: ANN001 - Qt callback
        if "propagateSizeHints" in message:
            return
        where = ""
        if context.file:
            where = f"{context.file}:{context.line}: "
        sys.stderr.write(f"{where}{message}\n")

    qInstallMessageHandler(handler)


def pump(milliseconds: int = 250) -> None:
    """Run the event loop for a while so the UI can settle.

    Rendering a page, laying out a grid and loading icons all happen on the
    event loop. Without giving it a turn the screenshot catches a half-drawn
    window.
    """

    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()
    QApplication.processEvents()


def grab(window: MainWindow, target: Path) -> None:
    """Save the window to *target* as a PNG."""

    screen = QGuiApplication.primaryScreen()
    if screen is None:  # pragma: no cover - every platform has one
        raise RuntimeError("Qt reported no screen")

    pump(150)

    # The widget paints itself into an image, so the result never contains
    # whatever happens to be behind the window on the desktop.
    pixmap = window.grab()
    if pixmap.isNull():  # pragma: no cover - defensive
        pixmap = screen.grabWindow(window.winId())
    if pixmap.isNull():  # pragma: no cover - defensive
        raise RuntimeError("Qt could not render the window")

    target.parent.mkdir(parents=True, exist_ok=True)
    if not pixmap.save(str(target), "PNG"):
        raise RuntimeError(f"could not write {target}")
    print(f"  {target.name:<34} {pixmap.width()}x{pixmap.height()}")

    if pixmap.width() != WINDOW_SIZE[0]:
        raise RuntimeError(
            f"{target.name} came out {pixmap.width()}px wide instead of "
            f"{WINDOW_SIZE[0]}px"
        )


def build_window(app: QApplication, theme: str) -> MainWindow:
    """Create a fresh main window painted in *theme*."""

    apply_theme(app, theme)

    settings = Settings()
    settings.theme = theme
    settings.sync()

    recent = RecentStore()
    seed_recents(recent, RECENT_ENTRIES)

    window = MainWindow(
        settings=settings,
        recent=recent,
        recovery=RecoveryStore(),
    )

    # The main window shrinks itself to the screen it is on. On a small
    # virtual screen that would change the size of the picture, so the
    # minimum size is pinned to the requested size and the automatic fit is
    # left alone.
    window.setMinimumSize(*WINDOW_SIZE)
    window.resize(*WINDOW_SIZE)
    return window


def show_at_size(window: MainWindow) -> None:
    """Show the window at the requested size instead of maximised.

    The main window opens maximised on a real desktop. A screenshot is
    better at a fixed size, so the maximised state is dropped again.

    The window is not mapped on the screen. ``WA_DontShowOnScreen`` makes Qt
    lay the widget out and paint it without ever handing a native window to
    the window manager, which otherwise resizes the window on its own and
    produces pictures of different sizes. The render is the same.
    """

    window.setAttribute(Qt.WA_DontShowOnScreen, True)
    window.setWindowState(Qt.WindowNoState)
    window.setMinimumSize(*WINDOW_SIZE)
    window.resize(*WINDOW_SIZE)
    window.show()
    pump(300)

    if window.isMaximized():  # pragma: no cover - defensive
        window.showNormal()
        window.resize(*WINDOW_SIZE)
        pump(200)


def build_pair(light: Path, dark: Path, target: Path) -> None:
    """Put the light and the dark picture next to each other.

    GitHub renders a README on a white page and on a dark page. A picture
    with a transparent background and a soft drop shadow fits both, so the
    pair is composed here instead of being shown as two separate images.
    """

    from PIL import Image, ImageDraw, ImageFilter

    left = Image.open(light).convert("RGBA")
    right = Image.open(dark).convert("RGBA")

    gap = 36
    margin = 28
    width = left.width + gap + right.width + margin * 2
    height = max(left.height, right.height) + margin * 2

    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    for x, image in ((margin, left), (margin + left.width + gap, right)):
        shadow_draw.rounded_rectangle(
            (x, margin + 10, x + image.width, margin + image.height + 10),
            radius=14,
            fill=(0, 0, 0, 110),
        )
    shadow = shadow.filter(ImageFilter.GaussianBlur(16))
    canvas.alpha_composite(shadow)

    for x, image in ((margin, left), (margin + left.width + gap, right)):
        mask = Image.new("L", image.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, image.width - 1, image.height - 1), radius=14, fill=255
        )
        rounded = Image.new("RGBA", image.size, (0, 0, 0, 0))
        rounded.paste(image, (0, 0), mask)
        canvas.alpha_composite(rounded, (x, margin))

    canvas.save(target, "PNG", optimize=True)
    print(f"  {target.name:<34} {canvas.width}x{canvas.height}")


def main(argv: list[str] | None = None) -> int:
    global WINDOW_SIZE

    parser = argparse.ArgumentParser(
        description="Capture light and dark screenshots of PDF Studio.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "docs" / "screenshots",
        help="directory the PNG files are written to",
    )
    parser.add_argument(
        "--sample",
        type=Path,
        default=DEFAULT_SAMPLE,
        help="PDF opened for the document screenshots",
    )
    parser.add_argument(
        "--form-sample",
        type=Path,
        default=DEFAULT_FORM,
        help="PDF opened for the form-filling screenshot",
    )
    parser.add_argument(
        "--size",
        default=f"{DEFAULT_SIZE[0]}x{DEFAULT_SIZE[1]}",
        help="window size WxH",
    )
    parser.add_argument(
        "--no-document",
        action="store_true",
        help="only capture the home screen",
    )
    parser.add_argument(
        "--native",
        action="store_true",
        help=(
            "render on the real display instead of the offscreen plugin; "
            "the result can differ by a few pixels"
        ),
    )
    args = parser.parse_args(argv)

    try:
        width, height = (int(part) for part in args.size.lower().split("x"))
    except ValueError:
        print(f"error: invalid --size '{args.size}', use WxH", file=sys.stderr)
        return 1
    WINDOW_SIZE = (width, height)

    platform = choose_platform(native=args.native)
    if platform:
        os.environ["QT_QPA_PLATFORM"] = platform
        if platform == "offscreen":
            hide_size_hint_warning()

    app = QApplication(sys.argv[:1])
    app.setApplicationName("PDF Studio")
    app.setApplicationDisplayName("PDF Studio")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("PDF Studio")
    app.setStyle("Fusion")

    screen = QGuiApplication.primaryScreen()
    screen_size = screen.size() if screen is not None else None
    print(f"platform {app.platformName()}, screen {screen_size}")

    sample = args.sample if args.sample.is_absolute() else (ROOT / args.sample)
    capture_document = not args.no_document and sample.is_file()
    if not args.no_document and not capture_document:
        print(f"warning: {sample} not found, only the home screen is captured")

    form = (
        args.form_sample
        if args.form_sample.is_absolute()
        else (ROOT / args.form_sample)
    )
    capture_form = not args.no_document and form.is_file()

    try:
        for theme in ("light", "dark"):
            print(f"{theme} theme")

            window = build_window(app, theme)
            show_at_size(window)

            grab(window, args.out_dir / f"home-{theme}.png")

            if capture_document:
                window.open_path(str(sample))
                pump(1500)
                grab(
                    window,
                    args.out_dir / f"document-{theme}-{sample.stem}.png",
                )

                # The page grid shows the page management tools: rotate,
                # reorder, insert, delete and extract.
                window._set_mode("organize")
                pump(900)
                grab(
                    window,
                    args.out_dir / f"organize-{theme}-{sample.stem}.png",
                )

            if capture_form:
                window.open_path(str(form))
                pump(1500)
                window._set_mode("fill")
                pump(900)
                grab(
                    window,
                    args.out_dir / f"form-{theme}-{form.stem}.png",
                )

            window.close()
            window.deleteLater()
            QApplication.processEvents()

        # A side-by-side picture for the README header.
        print("composing the pairs")
        build_pair(
            args.out_dir / "home-light.png",
            args.out_dir / "home-dark.png",
            args.out_dir / "hero-home.png",
        )
        if capture_document:
            build_pair(
                args.out_dir / f"document-light-{sample.stem}.png",
                args.out_dir / f"document-dark-{sample.stem}.png",
                args.out_dir / "hero-document.png",
            )
            build_pair(
                args.out_dir / f"organize-light-{sample.stem}.png",
                args.out_dir / f"organize-dark-{sample.stem}.png",
                args.out_dir / "hero-organize.png",
            )
        if capture_form:
            build_pair(
                args.out_dir / f"form-light-{form.stem}.png",
                args.out_dir / f"form-dark-{form.stem}.png",
                args.out_dir / "hero-form.png",
            )
    finally:
        shutil.rmtree(_STATE_HOME, ignore_errors=True)

    print(f"\nscreenshots written to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
