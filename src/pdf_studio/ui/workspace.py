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

"""One open document: reader, organize grid, shared render service and thumbnails."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from pdf_studio.core.document import DocumentSession
from pdf_studio.services.render import RenderResult, RenderService
from pdf_studio.services.search import SearchSource
from pdf_studio.ui.organize import OrganizeView
from pdf_studio.ui.viewer import DocumentViewer


class DocumentWorkspace(QWidget):
    documentChanged = Signal(bool)
    modifiedChanged = Signal(bool)
    saved = Signal(str)
    toast = Signal(str)
    thumbReady = Signal(int, object)
    thumbnailsInvalidated = Signal()
    readPageRequested = Signal(int)

    THUMB_ZOOM = 0.26

    def __init__(self, session: DocumentSession, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self._thumbs: dict[int, QPixmap] = {}
        self._thumb_pending: set[int] = set()
        self._mode = "read"

        data, revision = session.revision_bytes()
        self.render_service = RenderService(self)
        self.render_service.set_document(data, revision)
        self.render_service.rendered.connect(self._on_render_for_thumb)

        self.stack = QStackedWidget(self)
        self.viewer = DocumentViewer(session, self.render_service, self)
        self.organize = OrganizeView(self, self)
        self.stack.addWidget(self.viewer)
        self.stack.addWidget(self.organize)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

        self.viewer.toast.connect(self.toast)
        self.organize.toast.connect(self.toast)
        self.session.contentChanged.connect(self._on_content_changed)
        self.session.modifiedChanged.connect(self.modifiedChanged)
        self.session.saved.connect(self._on_saved)

    # ------------------------------------------------------------------ state
    @property
    def title(self) -> str:
        return self.session.display_name

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        if mode == "organize":
            self.stack.setCurrentWidget(self.organize)
            self.organize.reload(preserve_selection=True)
            self.organize._on_selection_changed()
        else:
            self.stack.setCurrentWidget(self.viewer)

    def activate(self) -> None:
        if self._mode == "organize":
            self.organize.reload(preserve_selection=True)
        else:
            self.viewer.setFocus(Qt.OtherFocusReason)
            self.viewer._refresh_visible()

    def open_page_in_reader(self, page: int) -> None:
        self.readPageRequested.emit(page)

    def search_source(self) -> SearchSource:
        if self.session.is_modified:
            return SearchSource(data=self.session.snapshot_bytes(), password=self.session.password)
        return SearchSource(path=str(self.session.path), password=self.session.password)

    # --------------------------------------------------------------- rendering
    def _on_content_changed(self, structural: bool) -> None:
        try:
            data, revision = self.session.revision_bytes()
            self.render_service.set_document(data, revision)
        except Exception:
            pass
        self._thumbs.clear()
        self._thumb_pending.clear()
        self.thumbnailsInvalidated.emit()
        self.viewer.on_document_changed(structural)
        self.organize.on_document_changed(structural)
        self.documentChanged.emit(structural)

    def _on_saved(self, path: str) -> None:
        self.saved.emit(path)

    def request_thumbnail(self, page: int) -> QPixmap | None:
        if page in self._thumbs:
            pm = self._thumbs[page]
            self.thumbReady.emit(page, pm)
            return pm
        if page not in self._thumb_pending:
            self._thumb_pending.add(page)
            self.render_service.request(
                page,
                self.THUMB_ZOOM,
                2.0,
                kind="thumb",
                annots=True,
            )
        return None

    def _on_render_for_thumb(self, result: RenderResult) -> None:
        if result.kind != "thumb":
            return
        self._thumb_pending.discard(result.page)
        image = result.image
        pm = QPixmap.fromImage(image)
        pm.setDevicePixelRatio(2.0)
        self._thumbs[result.page] = pm
        self.thumbReady.emit(result.page, pm)

    # ---------------------------------------------------------------- actions
    def undo(self) -> str | None:
        label = self.session.undo()
        return label

    def redo(self) -> str | None:
        label = self.session.redo()
        return label

    def stop(self) -> None:
        if getattr(self, "_stopped", False):
            return
        self._stopped = True
        self.viewer.shutdown()
        self.organize.set_workspace_active(False)
        self.render_service.stop()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.stop()
        super().closeEvent(event)

    def __del__(self) -> None:  # pragma: no cover - interpreter shutdown path
        try:
            self.stop()
        except Exception:  # noqa: BLE001
            pass
