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
