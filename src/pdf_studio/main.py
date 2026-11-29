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

"""PDF Studio application entry point."""

from __future__ import annotations

import argparse
import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer, Signal
from PySide6.QtGui import QFileOpenEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from pdf_studio import APP_ID, APP_NAME, __version__, icons
from pdf_studio.core.paths import log_dir
from pdf_studio.storage.settings import Settings
from pdf_studio.theme import apply_theme
from pdf_studio.ui.main_window import MainWindow

_LOG = logging.getLogger("pdf_studio")


class PdfStudioApplication(QApplication):
    """A QApplication that also receives files opened by the desktop."""

    fileOpenRequested = Signal(str)

    def event(self, event: QEvent) -> bool:  # noqa: N802 - Qt override
        if isinstance(event, QFileOpenEvent):
            path = event.file()
            if not path:
                try:
                    path = event.url().toLocalFile()
                except Exception:
                    path = ""
            if path:
                self.fileOpenRequested.emit(path)
                return True
        return super().event(event)


def _configure_logging() -> None:
    if any(isinstance(handler, RotatingFileHandler) for handler in _LOG.handlers):
        return
    _LOG.setLevel(logging.INFO)
    try:
        destination = log_dir() / "pdf-studio.log"
        handler = RotatingFileHandler(
            destination,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    _LOG.addHandler(handler)
    _LOG.propagate = False


def _install_exception_hook() -> None:
    def handle(exc_type, exc_value, exc_traceback) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        _LOG.error(
            "Unhandled exception\n%s",
            "".join(traceback.format_exception(exc_type, exc_value, exc_traceback)),
        )
        try:
            QMessageBox.critical(
                None,
                "Something went wrong",
                "PDF Studio hit an unexpected error. Your document is still on disk.\n\n"
                f"{exc_type.__name__}: {exc_value}\n\n"
                "Details were written to the application log.",
            )
        except Exception:
            pass

    sys.excepthook = handle


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pdf-studio",
        description="A local-first desktop PDF workspace.",
    )
    parser.add_argument(
        "files",
        nargs="*",
        metavar="PDF",
        help="PDF files to open at startup.",
    )
    parser.add_argument(
        "--theme",
        choices=("light", "dark"),
        help="Start with a specific appearance for this run.",
    )
    parser.add_argument(
        "--bridge",
        action="store_true",
        help=(
            "Serve the JSON-RPC bridge on stdin/stdout instead of starting the "
            "GUI. See docs/BRIDGE.md."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    _configure_logging()
    args = _parse_args(list(sys.argv[1:] if argv is None else argv))

    if args.bridge:
        # The sidecar shares the frozen bundle with the GUI, so a released
        # binary can serve the protocol documented in docs/BRIDGE.md without a
        # separate Python installation and without a second executable.
        from pdf_studio.bridge import serve

        return serve()

    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationDisplayName(APP_NAME)
    QApplication.setApplicationVersion(__version__)
    QApplication.setOrganizationName("PDF Studio")
    QApplication.setDesktopFileName(APP_ID)

    app = PdfStudioApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(True)

    settings = Settings()
    if args.theme:
        settings.theme = args.theme
        settings.sync()
    apply_theme(app, settings.theme)
    app.setWindowIcon(icons.app_icon())

    _install_exception_hook()

    window = MainWindow(settings=settings)
    app.fileOpenRequested.connect(window.open_path)
    window.show()

    paths = [str(Path(value).expanduser()) for value in args.files if value.strip()]
    if paths:
        QTimer.singleShot(0, lambda: window.open_paths(paths))
    QTimer.singleShot(250, window.offer_recovery)

    app.aboutToQuit.connect(settings.sync)
    app.aboutToQuit.connect(window.shutdown)
    _LOG.info("%s %s started", APP_NAME, __version__)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
