"""Off-thread document search with cancellation and incremental results."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, Signal

from pdf_studio.core.errors import PdfError
from pdf_studio.engines.pymupdf_engine import PdfEngineDocument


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
                    self.pageResults.emit(self.generation, page, matches)
                self.progress.emit(self.generation, page + 1, total)
                if count >= 1000:
                    break
            if not self._cancel.is_set():
                self.finished.emit(self.generation, count)
        except PdfError as exc:
            if not self._cancel.is_set():
                self.failed.emit(self.generation, str(exc))
        except Exception as exc:  # noqa: BLE001
            if not self._cancel.is_set():
                self.failed.emit(self.generation, f"Search failed: {exc}")
        finally:
            if doc is not None:
                doc.close()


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
        thread = _SearchThread(gen, source, query, self)
        self._thread = thread
        thread.pageResults.connect(self._on_page)
        thread.progress.connect(self._on_progress)
        thread.finished.connect(self._on_finished)
        thread.failed.connect(self._on_failed)
        thread.finished.connect(thread.deleteLater)
        thread.start()

    def cancel(self) -> None:
        thread = self._thread
        self._thread = None
        if thread is None:
            return
        try:
            if thread.isRunning():
                thread.cancel()
                thread.wait(1500)
        except RuntimeError:
            # The QThread can already be deleted by its finished -> deleteLater
            # chain while the controller still holds the Python wrapper.
            pass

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
