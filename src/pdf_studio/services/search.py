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

"""Off-thread document search with cancellation and incremental results."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, Signal

from pdf_studio.core.errors import PdfError
from pdf_studio.engines.pymupdf_engine import PdfEngineDocument
from pdf_studio.services.threads import reap_on_finish, thread_owner


@dataclass(frozen=True)
class SearchSource:
    path: str | None = None
    data: bytes | None = None
    password: str | None = None


class _SearchThread(QThread):
    pageResults = Signal(int, int, object)  # generation, page, matches
    progress = Signal(int, int, int)       # generation, done, total
    finished = Signal(int, int)            # generation, match count
    failed = Signal(int, str)

    def __init__(self, generation: int, source: SearchSource, query: str, parent=None) -> None:
        super().__init__(parent)
        self.generation = generation
        self._source = source
        self._query = query
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:  # noqa: D401
        doc: PdfEngineDocument | None = None
        try:
            doc = PdfEngineDocument(
                self._source.path,
                data=self._source.data,
                password=self._source.password,
            )
            total = doc.page_count
            count = 0
            for page in range(total):
                if self._cancel.is_set():
                    return
                matches = doc.search_page(page, self._query)
                if matches:
                    count += len(matches)
                    self._emit(self.pageResults, self.generation, page, matches)
                self._emit(self.progress, self.generation, page + 1, total)
                if count >= 1000:
                    break
            if not self._cancel.is_set():
                self._emit(self.finished, self.generation, count)
        except PdfError as exc:
            if not self._cancel.is_set():
                self._emit(self.failed, self.generation, str(exc))
        except Exception as exc:  # noqa: BLE001
            if not self._cancel.is_set():
                self._emit(self.failed, self.generation, f"Search failed: {exc}")
        finally:
            if doc is not None:
                doc.close()

    def _emit(self, signal, *args) -> None:
        """Emit a signal, tolerating a controller that was destroyed meanwhile."""
        try:
            signal.emit(*args)
        except RuntimeError:
            # The receiving controller was deleted while the search ran. The
            # results are no longer needed, so drop them instead of crashing.
            self._cancel.set()


class SearchController(QObject):
    pageResults = Signal(int, object)  # page, list[SearchMatch]
    progress = Signal(int, int)
    finished = Signal(int)
    failed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._generation = 0
        self._thread: _SearchThread | None = None
        self._query = ""
        self._total = 0
        self._count = 0

    @property
    def query(self) -> str:
        return self._query

    def start(self, source: SearchSource, query: str) -> None:
        self.cancel()
        query = query.strip()
        if not query:
            return
        self._generation += 1
        gen = self._generation
        self._query = query
        self._total = 0
        self._count = 0
        # The worker is owned by the application, not by this controller. A
        # QThread that is destroyed while it is still running aborts the
        # process, so the controller may be destroyed at any time without
        # taking the running worker with it. The application outlives both,
        # and the worker deletes itself once it has finished.
        owner = thread_owner(self)
        thread = _SearchThread(gen, source, query, owner)
        self._thread = thread
        thread.pageResults.connect(self._on_page)
        thread.progress.connect(self._on_progress)
        thread.finished.connect(self._on_finished)
        thread.failed.connect(self._on_failed)
        reap_on_finish(thread, owner)
        thread.start()

    def cancel(self) -> None:
        """Stop the running search and wait for the worker to exit."""
        thread = self._thread
        if thread is None:
            return
        try:
            if thread.isRunning():
                thread.cancel()
                # The worker checks the cancel flag once per page, so it
                # stops quickly. The reference is kept until the thread has
                # really stopped, otherwise Python could free the QThread
                # object while it is still running.
                thread.wait(5000)
                if thread.isRunning():
                    thread.wait()
        except RuntimeError:
            # The QThread was already deleted by its finished -> deleteLater
            # chain while the controller still holds the Python wrapper.
            pass
        try:
            if not thread.isRunning():
                self._thread = None
        except RuntimeError:
            self._thread = None

    def shutdown(self) -> None:
        """Stop the search and wait for the worker to exit.

        Called before the owning window goes away so no thread is left
        running against a destroyed document.
        """
        self.cancel()

    def _is_current(self, generation: int) -> bool:
        return generation == self._generation

    def _on_page(self, generation: int, page: int, matches) -> None:
        if not self._is_current(generation):
            return
        self._count += len(matches)
        self.pageResults.emit(page, list(matches))

    def _on_progress(self, generation: int, done: int, total: int) -> None:
        if not self._is_current(generation):
            return
        self._total = total
        self.progress.emit(done, total)

    def _on_finished(self, generation: int, count: int) -> None:
        if not self._is_current(generation):
            return
        self._thread = None
        self.finished.emit(count)

    def _on_failed(self, generation: int, message: str) -> None:
        if not self._is_current(generation):
            return
        self._thread = None
        self.failed.emit(message)
