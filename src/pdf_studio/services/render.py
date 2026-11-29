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

"""Background page rendering.

A dedicated render thread owns its own copy of the document. The UI thread never
touches the PDF engine while scrolling; stale requests are dropped by revision
and request token.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtGui import QImage

from pdf_studio.engines.pymupdf_engine import PdfEngineDocument, PdfError
from pdf_studio.services.threads import reap_on_finish, thread_owner


@dataclass(frozen=True)
class RenderJob:
    token: int
    page: int
    zoom: float
    dpr: float
    revision: int
    kind: str = "page"  # page | thumb
    annots: bool = True


@dataclass(frozen=True)
class RenderResult:
    token: int
    page: int
    zoom: float
    revision: int
    kind: str
    image: QImage


class _RenderWorker(QObject):
    rendered = Signal(object)
    failed = Signal(int, str)

    def __init__(self) -> None:
        super().__init__()
        self._doc: PdfEngineDocument | None = None
        self._revision = -1

    @Slot(int, bytes)
    def set_document(self, revision: int, data: bytes) -> None:
        if revision == self._revision and self._doc is not None:
            return
        old = self._doc
        self._doc = None
        if old is not None:
            old.close()
        try:
            self._doc = PdfEngineDocument(data=data)
            self._revision = revision
        except PdfError as exc:
            self._revision = revision
            self.failed.emit(-1, str(exc))

    @Slot(object)
    def render(self, job: RenderJob) -> None:
        if self._doc is None or job.revision != self._revision:
            return
        try:
            page = self._doc.render_page(job.page, job.zoom, dpr=job.dpr, annots=job.annots)
            image = QImage(
                page.samples,
                page.width,
                page.height,
                page.stride,
                QImage.Format.Format_RGB888,
            ).copy()
            image.setDevicePixelRatio(job.dpr)
            self.rendered.emit(
                RenderResult(
                    token=job.token,
                    page=job.page,
                    zoom=job.zoom,
                    revision=job.revision,
                    kind=job.kind,
                    image=image,
                )
            )
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(job.token, str(exc))


class RenderService(QObject):
    rendered = Signal(object)
    failed = Signal(int, str)

    _set_doc = Signal(int, bytes)
    _render_job = Signal(object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        # The thread is owned by the application, not by this service. A
        # QThread that is destroyed while it is still running aborts the
        # process, so the service may be destroyed at any time without
        # taking the running renderer with it. stop() shuts it down.
        owner = thread_owner(self)
        self._thread = QThread(owner)
        self._thread.setObjectName("pdf-render")
        self._worker = _RenderWorker()
        self._worker.moveToThread(self._thread)
        self._set_doc.connect(self._worker.set_document)
        self._render_job.connect(self._worker.render)
        self._worker.rendered.connect(self.rendered)
        self._worker.failed.connect(self.failed)
        self._thread.finished.connect(self._worker.deleteLater)
        reap_on_finish(self._thread, owner)
        self._thread.start()
        self._revision = -1
        self._token = 0
        self._stopped = False

    def set_document(self, data: bytes, revision: int) -> None:
        if self._stopped:
            return
        self._revision = revision
        self._set_doc.emit(revision, data)

    def request(
        self,
        page: int,
        zoom: float,
        dpr: float,
        *,
        kind: str = "page",
        annots: bool = True,
    ) -> int:
        if self._stopped:
            return -1
        self._token += 1
        job = RenderJob(
            token=self._token,
            page=page,
            zoom=zoom,
            dpr=dpr,
            revision=self._revision,
            kind=kind,
            annots=annots,
        )
        self._render_job.emit(job)
        return self._token

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        try:
            self._set_doc.disconnect()
            self._render_job.disconnect()
        except RuntimeError:
            pass
        self._thread.quit()
        if not self._thread.wait(4000):
            # The worker is busy with a render; let it finish before the
            # thread is torn down so the process is never aborted.
            self._thread.wait()
        try:
            self._thread.deleteLater()
        except RuntimeError:
            pass

    def __del__(self) -> None:  # pragma: no cover - interpreter shutdown path
        try:
            self.stop()
        except Exception:  # noqa: BLE001
            pass
