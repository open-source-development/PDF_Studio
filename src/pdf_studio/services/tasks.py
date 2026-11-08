"""Background task wrapper used for conversions and other slow work."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal


class BackgroundTask(QThread):
    """Run one callable off the UI thread.

    The callable receives a ``progress(message, done, total)`` function. It must
    return plain data (paths, counts, strings), never Qt widgets.
    """

    progress = Signal(str, int, int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        self.setObjectName("pdf-studio-task")

    def run(self) -> None:  # noqa: D401
        try:
            result = self._fn(
                lambda message, done=0, total=0: self.progress.emit(message, done, total)
            )
            self.done.emit(result)
        except Exception as exc:  # noqa: BLE001
            message = str(exc).strip() or exc.__class__.__name__
            self.failed.emit(message)
