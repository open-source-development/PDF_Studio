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

"""Organize workspace: a page grid with thumbnails, multi-select and drag reorder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from pdf_studio.core.document import DocumentSession
from pdf_studio.core.errors import PdfPasswordRequired


class OrganizeView(QWidget):
    toast = Signal(str)
    extractRequested = Signal(object, str)
    selectionChanged = Signal(int)

    THUMB_W = 156

    def __init__(self, workspace, parent=None) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.session: DocumentSession = workspace.session
        self._syncing = False
        self._active = True
        self._requested: set[int] = set()
        self.setObjectName("CanvasViewport")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        header = QFrame(self)
        header.setObjectName("HeaderBar")
        header.setFixedHeight(54)
        h = QHBoxLayout(header)
        h.setContentsMargins(22, 0, 18, 0)
        h.setSpacing(10)
        title = QLabel("Organize pages", header)
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        h.addWidget(title)
        self._count = QLabel("", header)
        self._count.setObjectName("Muted")
        h.addWidget(self._count)
        h.addStretch(1)
        hint = QLabel("Drag to reorder  ·  Shift-click for a range", header)
        hint.setObjectName("Hint")
        h.addWidget(hint)
        outer.addWidget(header)

        self.grid = QListWidget(self)
        self.grid.setObjectName("PageGrid")
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setSpacing(4)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setDragDropMode(QAbstractItemView.InternalMove)
        self.grid.setDefaultDropAction(Qt.MoveAction)
        self.grid.setDragEnabled(True)
        self.grid.setAcceptDrops(True)
        self.grid.setDropIndicatorShown(True)
        self.grid.setIconSize(QSize(self.THUMB_W, 200))
        self.grid.setUniformItemSizes(False)
        self.grid.setWordWrap(False)
        self.grid.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.grid.itemSelectionChanged.connect(self._on_selection_changed)
        self.grid.itemDoubleClicked.connect(self._on_double_click)
        self.grid.verticalScrollBar().valueChanged.connect(self._request_visible_thumbs)
        self.grid.model().rowsMoved.connect(self._on_rows_moved)
        outer.addWidget(self.grid, 1)

        self.workspace.thumbReady.connect(self._on_thumb)
        self.reload()

    def set_workspace_active(self, active: bool) -> None:
        """Prevent queued thumbnail work after the workspace has been closed."""
        if active == self._active:
            return
        self._active = active
        try:
            if active:
                self.workspace.thumbReady.connect(self._on_thumb)
            else:
                self.workspace.thumbReady.disconnect(self._on_thumb)
        except (RuntimeError, TypeError):
            pass

    # -------------------------------------------------------------------- build
    def _grid_size(self) -> QSize:
        width = max(220, self.grid.viewport().width())
        cols = max(1, width // (self.THUMB_W + 50))
        cell_w = max(self.THUMB_W + 20, (width - 24) // cols)
        return QSize(cell_w, 228)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.grid.setGridSize(self._grid_size())
        QTimer.singleShot(30, self._request_visible_thumbs)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.grid.setGridSize(self._grid_size())
        QTimer.singleShot(0, self._request_visible_thumbs)

    def reload(self, preserve_selection: bool = True) -> None:
        selected_before = set(self.selected_pages()) if preserve_selection else set()
        self._syncing = True
        self.grid.clear()
        self._requested.clear()
        for i in range(self.session.page_count):
            item = QListWidgetItem(f"Page {i + 1}")
            item.setData(Qt.UserRole, i)
            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
            item.setSizeHint(QSize(self._grid_size().width() - 12, 218))
            self.grid.addItem(item)
        self._syncing = False
        for row in range(self.grid.count()):
            if self.grid.item(row).data(Qt.UserRole) in selected_before:
                self.grid.item(row).setSelected(True)
        self._count.setText(f"{self.session.page_count} pages")
        self.grid.setGridSize(self._grid_size())
        QTimer.singleShot(0, self._request_visible_thumbs)

    def on_document_changed(self, structural: bool) -> None:
        if structural:
            self.reload()
        else:
            self._requested.clear()
            for i in range(self.grid.count()):
                self.grid.item(i).setIcon(QIcon())
            QTimer.singleShot(0, self._request_visible_thumbs)

    # ------------------------------------------------------------------ thumbs
    def _request_visible_thumbs(self) -> None:
        if not self._active or not self.isVisible():
            return
        vp = self.grid.viewport().rect().adjusted(0, -300, 0, 300)
        for i in range(self.grid.count()):
            item = self.grid.item(i)
            if item.icon().isNull():
                rect = self.grid.visualItemRect(item)
                if rect.intersects(vp):
                    page = int(item.data(Qt.UserRole))
                    if page not in self._requested:
                        self._requested.add(page)
                        self.workspace.request_thumbnail(page)

    def _on_thumb(self, page: int, pixmap: QPixmap) -> None:
        if not (0 <= page < self.grid.count()):
            return
        item = self.grid.item(page)
        if item is None or int(item.data(Qt.UserRole)) != page:
            return
        icon = QIcon(pixmap)
        item.setIcon(icon)

    # ----------------------------------------------------------------- select
    def selected_pages(self) -> list[int]:
        pages = [int(item.data(Qt.UserRole)) for item in self.grid.selectedItems()]
        pages.sort()
        return pages

    def _on_selection_changed(self) -> None:
        pages = self.selected_pages()
        if pages:
            self._count.setText(f"{self.session.page_count} pages  ·  {len(pages)} selected")
        else:
            self._count.setText(f"{self.session.page_count} pages")
        self.selectionChanged.emit(len(pages))

    def _on_double_click(self, item: QListWidgetItem) -> None:
        page = int(item.data(Qt.UserRole))
        # Show the page in the regular reader.
        if hasattr(self.workspace, "open_page_in_reader"):
            self.workspace.open_page_in_reader(page)

    # ----------------------------------------------------------------- reorder
    def _on_rows_moved(self, *_args) -> None:
        if self._syncing:
            return
        order = [int(self.grid.item(i).data(Qt.UserRole)) for i in range(self.grid.count())]
        if sorted(order) != list(range(len(order))) or order == list(range(len(order))):
            self.reload()
            return
        try:
            self.session.reorder_pages(order)
        except Exception as exc:
            self.toast.emit(str(exc))
            self.reload()

    # ---------------------------------------------------------------- page ops
    def rotate_selected(self, delta: int) -> None:
        pages = self.selected_pages()
        if not pages:
            self.toast.emit("Select one or more pages first.")
            return
        try:
            self.session.rotate_pages(pages, delta)
            self.reload(preserve_selection=True)
        except Exception as exc:
            self.toast.emit(str(exc))

    def delete_selected(self) -> None:
        pages = self.selected_pages()
        if not pages:
            self.toast.emit("Select one or more pages first.")
            return
        if len(pages) >= self.session.page_count:
            self.toast.emit("A document must keep at least one page.")
            return
        answer = QMessageBox.question(
            self,
            "Delete pages",
            f"Delete {len(pages)} selected page{'s' if len(pages) != 1 else ''}?\n"
            "This is reversible with Undo until the document is closed.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self.session.delete_pages(pages)
        except Exception as exc:
            self.toast.emit(str(exc))

    def duplicate_selected(self) -> None:
        pages = self.selected_pages()
        if not pages:
            self.toast.emit("Select one or more pages first.")
            return
        try:
            for page in reversed(pages):
                self.session.duplicate_page(page)
        except Exception as exc:
            self.toast.emit(str(exc))

    def insert_blank(self) -> None:
        pages = self.selected_pages()
        at = (max(pages) + 1) if pages else self.session.page_count
        try:
            self.session.insert_blank_page(at)
        except Exception as exc:
            self.toast.emit(str(exc))

    def move_selected(self, delta: int) -> None:
        pages = self.selected_pages()
        if not pages:
            self.toast.emit("Select one or more pages first.")
            return
        order = list(range(self.session.page_count))
        if delta < 0:
            for page in pages:
                if page > 0 and page - 1 not in pages:
                    order[page - 1], order[page] = order[page], order[page - 1]
        else:
            for page in reversed(pages):
                if page < len(order) - 1 and page + 1 not in pages:
                    order[page + 1], order[page] = order[page], order[page + 1]
        try:
            self.session.reorder_pages(order)
            self.reload()
            # Restore selection to moved pages.
            for i in range(self.grid.count()):
                if int(self.grid.item(i).data(Qt.UserRole)) in pages:
                    self.grid.item(i).setSelected(True)
        except Exception as exc:
            self.toast.emit(str(exc))

    def extract_selected(self) -> None:
        pages = self.selected_pages()
        if not pages:
            self.toast.emit("Select one or more pages first.")
            return
        default = str(self.session.path.with_name(f"{self.session.path.stem}_extract.pdf"))
        path, _ = QFileDialog.getSaveFileName(self, "Extract pages", default, "PDF documents (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        # Let the application window own output validation: it can reject a
        # target already open in any tab and confirm replacing an existing file.
        self.extractRequested.emit(pages, path)

    def insert_pdf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Insert PDF", "", "PDF documents (*.pdf)")
        if not path:
            return
        pages = self.selected_pages()
        at = (max(pages) + 1) if pages else self.session.page_count
        password = None
        for _ in range(4):
            try:
                self.session.insert_pdf(at, path, password=password)
                self.toast.emit("PDF pages inserted.")
                return
            except PdfPasswordRequired:
                password, ok = QInputDialog.getText(
                    self, "Password required", "Password for the inserted PDF:", QLineEdit.Password
                )
                if not ok:
                    return
            except Exception as exc:
                self.toast.emit(str(exc))
                return

    def merge_into(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Merge PDFs into this document", "", "PDF documents (*.pdf)"
        )
        if not paths:
            return
        at = self.session.page_count
        try:
            for path in paths:
                try:
                    self.session.insert_pdf(at, path)
                except PdfPasswordRequired:
                    from pdf_studio.ui.dialogs import PasswordDialog

                    password = PasswordDialog.ask(self, Path(path).name)
                    if password is None:
                        break
                    self.session.insert_pdf(at, path, password=password)
                at = self.session.page_count
            self.toast.emit("PDFs merged into this document.")
        except Exception as exc:
            self.toast.emit(str(exc))

    def selection_summary(self) -> str:
        pages = self.selected_pages()
        if not pages:
            return f"{self.session.page_count} pages"
        return f"{len(pages)} of {self.session.page_count} selected"
