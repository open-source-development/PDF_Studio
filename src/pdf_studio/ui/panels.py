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

"""Left context rail and right properties panel."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pdf_studio import icons
from pdf_studio.core.types import AnnotationInfo, FormFieldInfo, SearchMatch
from pdf_studio.core.utils import human_size, pdf_date, short_path
from pdf_studio.theme import palette
from pdf_studio.ui.widgets import (
    Badge,
    EllipsisLabel,
    SearchField,
    SectionLabel,
    icon_button,
    rail_button,
)

TAB_PAGES = 0
TAB_BOOKMARKS = 1
TAB_COMMENTS = 2
TAB_ATTACHMENTS = 3
TAB_SEARCH = 4

_TAB_INFO = [
    ("pages", "gallery-vertical", "Thumbnails"),
    ("bookmarks", "bookmark", "Bookmarks"),
    ("comments", "message-square", "Comments"),
    ("attachments", "paperclip", "Attachments"),
    ("search", "search", "Search"),
]


class LeftPanel(QFrame):
    pageRequested = Signal(int)
    annotationSelected = Signal(object)
    annotationDeleteRequested = Signal(object)
    collapseRequested = Signal()
    searchRequested = Signal(str)
    searchNextRequested = Signal()
    searchPrevRequested = Signal()
    searchResultActivated = Signal(int)
    toast = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelBorderRight")
        self._workspace = None
        self._session = None
        self._syncing_page = False
        self._syncing_search = False
        self._thumb_loaded: set[int] = set()
        self._current_tab = TAB_PAGES
        self._annotation_map: dict[str, AnnotationInfo] = {}
        self._search_items: list[QListWidgetItem] = []
        self._search_matches: list[object] = []
        self._search_active = -1

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        rail = QFrame(self)
        rail.setObjectName("Panel")
        rail.setFixedWidth(43)
        rl = QVBoxLayout(rail)
        rl.setContentsMargins(2, 8, 2, 8)
        rl.setSpacing(2)
        self._rail_group = QButtonGroup(self)
        self._rail_group.setExclusive(True)
        self._rail_buttons: list[QToolButton] = []
        for i, (key, icon_name, tooltip) in enumerate(_TAB_INFO):
            btn = rail_button(icon_name, tooltip)
            btn.clicked.connect(lambda _=False, idx=i: self.show_tab(idx))
            self._rail_group.addButton(btn, i)
            self._rail_buttons.append(btn)
            rl.addWidget(btn, 0, Qt.AlignHCenter)
        rl.addStretch(1)
        collapse = icon_button("chevron-left", "Hide panel", size=16, button_size=34)
        collapse.clicked.connect(self.collapseRequested)
        rl.addWidget(collapse, 0, Qt.AlignHCenter)
        self._collapse_rail = collapse
        root.addWidget(rail)
        root.addWidget(self._vline())

        content = QWidget(self)
        content.setObjectName("Panel")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        header = QFrame(content)
        header.setFixedHeight(46)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(13, 0, 7, 0)
        hl.setSpacing(6)
        self._title = QLabel("Thumbnails", header)
        self._title.setObjectName("PanelTitle")
        hl.addWidget(self._title)
        self._count_label = QLabel("", header)
        self._count_label.setObjectName("Faint")
        self._count_label.setStyleSheet("font-size: 11px;")
        hl.addWidget(self._count_label)
        hl.addStretch(1)
        collapse2 = icon_button("chevron-left", "Hide panel", size=15, button_size=26)
        collapse2.clicked.connect(self.collapseRequested)
        hl.addWidget(collapse2)
        self._collapse_header = collapse2
        cl.addWidget(header)
        cl.addWidget(self._hline())

        self.stack = QStackedWidget(content)
        self.stack.addWidget(self._build_pages_page())
        self.stack.addWidget(self._build_bookmarks_page())
        self.stack.addWidget(self._build_comments_page())
        self.stack.addWidget(self._build_attachments_page())
        self.stack.addWidget(self._build_search_page())
        cl.addWidget(self.stack, 1)
        root.addWidget(content, 1)

        self._rail_buttons[0].setChecked(True)
        self.show_tab(TAB_PAGES)

    @staticmethod
    def _vline() -> QFrame:
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet(f"background: {palette().border};")
        return line

    @staticmethod
    def _hline() -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {palette().border};")
        return line

    # ------------------------------------------------------------------- build
    def _build_pages_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(7, 6, 7, 6)
        self.thumb_list = QListWidget(page)
        self.thumb_list.setObjectName("ThumbList")
        self.thumb_list.setViewMode(QListWidget.IconMode)
        self.thumb_list.setResizeMode(QListWidget.Adjust)
        self.thumb_list.setMovement(QListWidget.Static)
        self.thumb_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.thumb_list.setIconSize(QSize(108, 142))
        self.thumb_list.setGridSize(QSize(196, 183))
        self.thumb_list.setSpacing(2)
        self.thumb_list.setUniformItemSizes(True)
        self.thumb_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.thumb_list.setWordWrap(True)
        self.thumb_list.currentItemChanged.connect(self._on_thumb_current)
        self.thumb_list.verticalScrollBar().valueChanged.connect(self._request_visible_thumbs)
        layout.addWidget(self.thumb_list)
        return page

    def _build_bookmarks_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(6, 6, 6, 6)
        self.bookmark_tree = QTreeWidget(page)
        self.bookmark_tree.setHeaderHidden(True)
        self.bookmark_tree.setIndentation(12)
        self.bookmark_tree.setIconSize(QSize(14, 14))
        self.bookmark_tree.setAnimated(False)
        self.bookmark_tree.itemClicked.connect(self._on_bookmark)
        self.bookmark_tree.itemDoubleClicked.connect(self._on_bookmark)
        layout.addWidget(self.bookmark_tree)
        return page

    def _build_comments_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(3, 4, 3, 4)
        self.comment_list = QListWidget(page)
        self.comment_list.setObjectName("CommentList")
        self.comment_list.setWordWrap(True)
        self.comment_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.comment_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.comment_list.customContextMenuRequested.connect(self._comment_context_menu)
        self.comment_list.currentItemChanged.connect(self._on_comment_current)
        layout.addWidget(self.comment_list)
        return page

    def _build_attachments_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(3, 4, 3, 4)
        self.attachment_list = QListWidget(page)
        self.attachment_list.setWordWrap(True)
        self.attachment_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.attachment_list.itemDoubleClicked.connect(self._on_attachment_open)
        self.attachment_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.attachment_list.customContextMenuRequested.connect(self._attachment_context_menu)
        layout.addWidget(self.attachment_list)
        return page

    def _build_search_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 6)
        layout.setSpacing(7)
        self.search_field = SearchField("Search in document", page)
        self.search_field.returnPressed.connect(
            lambda: self.searchRequested.emit(self.search_field.text())
        )
        layout.addWidget(self.search_field)
        nav = QHBoxLayout()
        nav.setSpacing(4)
        self.search_status = QLabel("Enter a word or phrase", page)
        self.search_status.setObjectName("Hint")
        self.search_status.setWordWrap(True)
        nav.addWidget(self.search_status, 1)
        prev = icon_button("chevron-up", "Previous match", size=14, button_size=24)
        prev.clicked.connect(self.searchPrevRequested)
        nxt = icon_button("chevron-down", "Next match", size=14, button_size=24)
        nxt.clicked.connect(self.searchNextRequested)
        nav.addWidget(prev)
        nav.addWidget(nxt)
        layout.addLayout(nav)
        self.search_list = QListWidget(page)
        self.search_list.setWordWrap(True)
        self.search_list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.search_list.setSpacing(1)
        self.search_list.currentItemChanged.connect(self._on_search_current)
        layout.addWidget(self.search_list, 1)
        return page

    # ---------------------------------------------------------------- workspace
    def set_workspace(self, workspace) -> None:
        if self._workspace is workspace:
            self.refresh()
            return
        if self._workspace is not None:
            try:
                self._workspace.thumbReady.disconnect(self._on_thumb)
                self._workspace.thumbnailsInvalidated.disconnect(self._on_thumbs_invalidated)
            except (RuntimeError, TypeError):
                pass
        self._workspace = workspace
        self._session = workspace.session if workspace else None
        if workspace is not None:
            workspace.thumbReady.connect(self._on_thumb)
            workspace.thumbnailsInvalidated.connect(self._on_thumbs_invalidated)
        self.refresh()

    def show_tab(self, index: int) -> None:
        if index < 0 or index >= len(_TAB_INFO):
            return
        self._current_tab = index
        self.stack.setCurrentIndex(index)
        self._title.setText(_TAB_INFO[index][2])
        for i, btn in enumerate(self._rail_buttons):
            btn.setChecked(i == index)
        if index == TAB_SEARCH:
            QTimer.singleShot(0, self.search_field.setFocus)
        self._update_counts()

    def focus_search(self) -> None:
        self.show_tab(TAB_SEARCH)
        QTimer.singleShot(0, self.search_field.setFocus)
        self.search_field.selectAll()

    def refresh(self) -> None:
        self._populate_thumbs()
        self._populate_bookmarks()
        self._populate_comments()
        self._populate_attachments()
        self._update_counts()

    def on_document_changed(self, structural: bool) -> None:
        if structural:
            self.refresh()
        else:
            self._populate_comments()
            self._populate_attachments()
            self._update_counts()
        self.set_current_page(self._session_page())

    def _session_page(self) -> int:
        if self._workspace is None:
            return 0
        return self._workspace.viewer.current_page

    # --------------------------------------------------------------- thumbnails
    def _populate_thumbs(self) -> None:
        self._syncing_page = True
        self.thumb_list.clear()
        self._thumb_loaded.clear()
        self._thumb_items: dict[int, QListWidgetItem] = {}
        if self._session is None:
            self._syncing_page = False
            return
        placeholder = icons.pixmap("file-text", 36, palette().faint)
        for i in range(self._session.page_count):
            item = QListWidgetItem(f"Page {i + 1}")
            item.setData(Qt.UserRole, i)
            item.setTextAlignment(Qt.AlignHCenter | Qt.AlignBottom)
            item.setIcon(QIcon(placeholder))
            item.setToolTip(f"Page {i + 1}")
            self.thumb_list.addItem(item)
            self._thumb_items[i] = item
        self._syncing_page = False
        self.set_current_page(self._session_page())
        QTimer.singleShot(0, self._request_visible_thumbs)

    def set_current_page(self, page: int) -> None:
        if not hasattr(self, "_thumb_items"):
            return
        item = self._thumb_items.get(page)
        if item is None:
            return
        self._syncing_page = True
        self.thumb_list.setCurrentItem(item)
        self.thumb_list.scrollToItem(item, QAbstractItemView.EnsureVisible)
        self._syncing_page = False

    def _on_thumb_current(self, current: QListWidgetItem | None, _previous) -> None:
        if self._syncing_page or current is None:
            return
        page = current.data(Qt.UserRole)
        if page is not None:
            self.pageRequested.emit(int(page))

    def _request_visible_thumbs(self) -> None:
        if self._workspace is None or not self.thumb_list.isVisible():
            return
        vp = self.thumb_list.viewport().rect().adjusted(0, -180, 0, 180)
        for i in range(self.thumb_list.count()):
            item = self.thumb_list.item(i)
            page = int(item.data(Qt.UserRole))
            if page in self._thumb_loaded:
                continue
            if self.thumb_list.visualItemRect(item).intersects(vp):
                self._thumb_loaded.add(page)
                self._workspace.request_thumbnail(page)

    def _on_thumb(self, page: int, pixmap: QPixmap) -> None:
        if not hasattr(self, "_thumb_items"):
            return
        item = self._thumb_items.get(page)
        if item is not None:
            item.setIcon(QIcon(pixmap))
            self._thumb_loaded.add(page)

    def _on_thumbs_invalidated(self) -> None:
        self._thumb_loaded.clear()
        for item in getattr(self, "_thumb_items", {}).values():
            item.setIcon(QIcon(icons.pixmap("file-text", 36, palette().faint)))
        QTimer.singleShot(0, self._request_visible_thumbs)

    # ---------------------------------------------------------------- bookmarks
    def _populate_bookmarks(self) -> None:
        self.bookmark_tree.clear()
        if self._session is None:
            return
        outline = self._session.outline()
        if not outline:
            empty = QTreeWidgetItem(["No bookmarks in this document"])
            empty.setFlags(Qt.NoItemFlags)
            empty.setForeground(0, QColor(palette().faint))
            self.bookmark_tree.addTopLevelItem(empty)
            return
        parents: list[QTreeWidgetItem] = []
        for entry in outline:
            item = QTreeWidgetItem([entry.title])
            item.setData(0, Qt.UserRole, entry.page)
            item.setIcon(0, icons.icon("bookmark"))
            item.setToolTip(0, f"Page {entry.page + 1}" if entry.page >= 0 else entry.title)
            while len(parents) >= entry.level:
                parents.pop()
            if parents:
                parents[-1].addChild(item)
            else:
                self.bookmark_tree.addTopLevelItem(item)
            parents.append(item)
        self.bookmark_tree.expandAll()

    def _on_bookmark(self, item: QTreeWidgetItem, _column: int) -> None:
        page = item.data(0, Qt.UserRole)
        if page is not None and int(page) >= 0:
            self.pageRequested.emit(int(page))

    # ---------------------------------------------------------------- comments
    def _populate_comments(self) -> None:
        if not hasattr(self, "comment_list"):
            return
        current_key = None
        cur = self.comment_list.currentItem()
        if cur is not None:
            current_key = cur.data(Qt.UserRole)
        self.comment_list.clear()
        self._annotation_map.clear()
        if self._session is None:
            return
        try:
            annotations = self._session.annotations()
        except Exception:
            annotations = []
        if not annotations:
            item = QListWidgetItem("No comments or annotations yet.\nUse the Comment workspace to add one.")
            item.setFlags(Qt.NoItemFlags)
            item.setForeground(QColor(palette().faint))
            self.comment_list.addItem(item)
            return
        selected_item = None
        for ann in annotations:
            key = ann.key
            self._annotation_map[key] = ann
            item = QListWidgetItem()
            item.setData(Qt.UserRole, key)
            item.setToolTip(ann.content or ann.type_name)
            item.setSizeHint(QSize(0, 70))
            row = self._comment_row(ann)
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
            self.comment_list.addItem(item)
            self.comment_list.setItemWidget(item, row)
            if key == current_key:
                selected_item = item
        if selected_item is not None:
            self._syncing_page = True
            self.comment_list.setCurrentItem(selected_item)
            self._syncing_page = False

    def _comment_row(self, ann: AnnotationInfo) -> QWidget:
        row = QFrame(self.comment_list)
        row.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(8, 7, 8, 7)
        layout.setSpacing(9)
        icon = QLabel(row)
        icon.setPixmap(icons.pixmap(ann.icon_name, 16, palette().accent))
        icon.setFixedSize(18, 18)
        icon.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        layout.addWidget(icon)
        col = QVBoxLayout()
        col.setSpacing(1)
        title = QLabel(f"Page {ann.page + 1}  ·  {ann.type_name}", row)
        title.setStyleSheet("font-size: 11px; font-weight: 600;")
        content = ann.content.strip() or "No comment text"
        if len(content) > 120:
            content = content[:117] + "…"
        snippet = QLabel(content, row)
        snippet.setObjectName("Hint")
        snippet.setWordWrap(True)
        author = QLabel(ann.author.strip() or "You", row)
        author.setObjectName("Faint")
        author.setStyleSheet("font-size: 10px;")
        col.addWidget(title)
        col.addWidget(snippet)
        col.addWidget(author)
        layout.addLayout(col, 1)
        return row

    def _on_comment_current(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None or self._syncing_page:
            return
        key = current.data(Qt.UserRole)
        if key and key in self._annotation_map:
            ann = self._annotation_map[key]
            self.pageRequested.emit(ann.page)
            self.annotationSelected.emit(ann)

    def select_annotation(self, info: AnnotationInfo) -> None:
        self.show_tab(TAB_COMMENTS)
        self._populate_comments()
        for i in range(self.comment_list.count()):
            item = self.comment_list.item(i)
            if item.data(Qt.UserRole) == info.key:
                self._syncing_page = True
                self.comment_list.setCurrentItem(item)
                self._syncing_page = False
                break

    def _comment_context_menu(self, point) -> None:
        item = self.comment_list.itemAt(point)
        if item is None:
            return
        key = item.data(Qt.UserRole)
        ann = self._annotation_map.get(key)
        if ann is None:
            return
        menu = QMenu(self)
        go = menu.addAction(icons.icon("arrow-up"), "Go to annotation")
        go.triggered.connect(lambda: self.pageRequested.emit(ann.page))
        menu.addSeparator()
        delete = menu.addAction(icons.icon("trash-2"), "Delete annotation")
        delete.triggered.connect(lambda: self.annotationDeleteRequested.emit(ann))
        menu.exec(self.comment_list.mapToGlobal(point))

    # -------------------------------------------------------------- attachments
    def _populate_attachments(self) -> None:
        if not hasattr(self, "attachment_list"):
            return
        self.attachment_list.clear()
        if self._session is None:
            return
        try:
            attachments = self._session.attachments()
        except Exception:
            attachments = []
        if not attachments:
            item = QListWidgetItem("No embedded attachments")
            item.setFlags(Qt.NoItemFlags)
            item.setForeground(QColor(palette().faint))
            self.attachment_list.addItem(item)
            return
        for att in attachments:
            item = QListWidgetItem(f"{att.name}\n{human_size(att.size)}")
            item.setIcon(icons.icon("paperclip"))
            item.setData(Qt.UserRole, att.name)
            item.setToolTip(att.description or att.name)
            item.setSizeHint(QSize(0, 50))
            self.attachment_list.addItem(item)

    def _on_attachment_open(self, item: QListWidgetItem) -> None:
        name = item.data(Qt.UserRole)
        if not name or self._session is None:
            return
        default = str(Path.home() / str(name))
        path, _ = QFileDialog.getSaveFileName(self, "Save attachment", default)
        if not path:
            return
        try:
            data = self._session.attachment_bytes(str(name))
            Path(path).write_bytes(data)
            self.toast.emit(f"Attachment saved to {Path(path).name}.")
        except Exception as exc:
            self.toast.emit(str(exc))

    def _attachment_context_menu(self, point) -> None:
        item = self.attachment_list.itemAt(point)
        if item is None:
            return
        name = item.data(Qt.UserRole)
        if not name:
            return
        menu = QMenu(self)
        save = menu.addAction(icons.icon("download"), "Save attachment…")
        save.triggered.connect(lambda: self._on_attachment_open(item))
        if self._session is not None:
            remove = menu.addAction(icons.icon("trash-2"), "Remove attachment")
            remove.triggered.connect(lambda: self._remove_attachment(str(name)))
        menu.exec(self.attachment_list.mapToGlobal(point))

    def _remove_attachment(self, name: str) -> None:
        if self._session is None:
            return
        answer = QMessageBox.question(
            self,
            "Remove attachment",
            f"Remove the embedded attachment '{name}'?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            self._session.remove_attachment(name)
            self.toast.emit("Attachment removed.")
        except Exception as exc:
            self.toast.emit(str(exc))

    # ------------------------------------------------------------------- search
    def search_started(self, query: str) -> None:
        self.show_tab(TAB_SEARCH)
        self.search_field.setText(query)
        self.search_list.clear()
        self._search_items = []
        self._search_matches = []
        self._search_active = -1
        self.search_status.setText("Searching…")
        self._update_counts()

    def add_search_matches(self, page: int, matches: list[SearchMatch]) -> None:
        for match in matches:
            idx = len(self._search_matches)
            self._search_matches.append(match)
            text = match.snippet or f"Page {page + 1}"
            if len(text) > 150:
                text = text[:147] + "…"
            item = QListWidgetItem(f"Page {page + 1}\n{text}")
            item.setIcon(icons.icon("file-search"))
            item.setData(Qt.UserRole, idx)
            item.setSizeHint(QSize(0, 58))
            item.setToolTip(text)
            self.search_list.addItem(item)
            self._search_items.append(item)
        self.search_status.setText(f"{len(self._search_matches)} matches…")
        self._update_counts()

    def finish_search(self, count: int) -> None:
        self.search_status.setText(
            f"{count} match{'es' if count != 1 else ''}" if count else "No matches found"
        )
        if count:
            self.search_status.setText(f"{count} match{'es' if count != 1 else ''}  ·  case-insensitive")
        self._update_counts()

    def search_failed(self, message: str) -> None:
        self.search_status.setText(message)
        self.search_status.setStyleSheet(f"color: {palette().danger};")

    def reset_search(self) -> None:
        self.search_list.clear()
        self._search_items = []
        self._search_matches = []
        self._search_active = -1
        self.search_field.clear()
        self.search_status.setText("Enter a word or phrase")
        self.search_status.setStyleSheet("")
        self._update_counts()

    def refresh_theme(self) -> None:
        for i, (_key, icon_name, _tooltip) in enumerate(_TAB_INFO):
            self._rail_buttons[i].setIcon(icons.icon(icon_name))
        self._collapse_rail.setIcon(icons.icon("chevron-left"))
        self._collapse_header.setIcon(icons.icon("chevron-left"))
        actions = self.search_field.actions()
        if actions:
            actions[0].setIcon(icons.icon("search", palette().faint))
        self.refresh()

    def set_active_result(self, index: int) -> None:
        if not (0 <= index < len(self._search_items)):
            return
        self._search_active = index
        item = self._search_items[index]
        self._syncing_search = True
        self.search_list.setCurrentItem(item)
        self.search_list.scrollToItem(item, QAbstractItemView.EnsureVisible)
        self._syncing_search = False
        match = self._search_matches[index]
        self.search_status.setText(
            f"Match {index + 1} of {len(self._search_items)}  ·  page {match.page + 1}"
        )

    def _on_search_current(self, current: QListWidgetItem | None, _previous) -> None:
        if current is None or self._syncing_search:
            return
        idx = current.data(Qt.UserRole)
        if idx is not None:
            self._search_active = int(idx)
            self.searchResultActivated.emit(int(idx))

    # ------------------------------------------------------------------ counts
    def _update_counts(self) -> None:
        tab = self._current_tab
        text = ""
        if self._session is None:
            text = ""
        elif tab == TAB_PAGES:
            text = f"{self._session.page_count} pages"
        elif tab == TAB_BOOKMARKS:
            try:
                n = len(self._session.outline())
            except Exception:
                n = 0
            text = f"{n} bookmark{'s' if n != 1 else ''}" if n else "none"
        elif tab == TAB_COMMENTS:
            try:
                n = len(self._session.annotations())
            except Exception:
                n = 0
            text = f"{n}" if n else "none"
        elif tab == TAB_ATTACHMENTS:
            try:
                n = len(self._session.attachments())
            except Exception:
                n = 0
            text = f"{n}" if n else "none"
        elif tab == TAB_SEARCH:
            text = f"{len(self._search_items)}" if self._search_items else ""
        self._count_label.setText(text)


class RightPanel(QFrame):
    closeRequested = Signal()
    editMetadataRequested = Signal()
    annotationUpdateRequested = Signal(int, int, str)
    annotationDeleteRequested = Signal(int, int)
    annotationColorRequested = Signal(int, int, object)
    formValueChanged = Signal(int, str, object)
    signaturePlacementRequested = Signal(int)
    pageRequested = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelBorderLeft")
        self._session = None
        self._context = "document"
        self._annotation: AnnotationInfo | None = None
        self._building = False
        self._form_widgets: dict[tuple[int, str], QWidget] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame(self)
        header.setFixedHeight(46)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(15, 0, 8, 0)
        self._title = QLabel("Document", header)
        self._title.setObjectName("PanelTitle")
        hl.addWidget(self._title, 1)
        close = icon_button("x", "Hide properties", size=14, button_size=26)
        close.clicked.connect(self.closeRequested)
        hl.addWidget(close)
        self._close_btn = close
        root.addWidget(header)
        root.addWidget(LeftPanel._hline())

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.body = QWidget(self.scroll)
        self.body.setObjectName("Panel")
        self.vbox = QVBoxLayout(self.body)
        self.vbox.setContentsMargins(15, 14, 15, 20)
        self.vbox.setSpacing(12)
        self.scroll.setWidget(self.body)
        root.addWidget(self.scroll, 1)

    # ------------------------------------------------------------------ helpers
    def _clear(self) -> None:
        self._form_widgets.clear()
        while self.vbox.count():
            item = self.vbox.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # deleteLater() keeps the old widget alive until the event loop
                # catches up. Hide it immediately so a refresh never paints the
                # previous panel behind the new one during that window.
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _add_section(self, title: str) -> None:
        label = SectionLabel(title, self.body)
        self.vbox.addWidget(label)

    def _add_row(self, parent_layout, label: str, value: str, *, mono: bool = False) -> QLabel:
        row = QHBoxLayout()
        row.setSpacing(8)
        key = QLabel(label, self.body)
        key.setObjectName("Faint")
        key.setFixedWidth(93)
        key.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        val = QLabel(value or "—", self.body)
        val.setWordWrap(True)
        val.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if mono:
            val.setStyleSheet("font-family: 'IBM Plex Mono', monospace; font-size: 11px;")
        row.addWidget(key)
        row.addWidget(val, 1)
        parent_layout.addLayout(row)
        return val

    def _button(self, text: str, *, primary: bool = False, danger: bool = False) -> QPushButton:
        btn = QPushButton(text, self.body)
        if primary:
            btn.setObjectName("Primary")
        elif danger:
            btn.setObjectName("Danger")
            btn.setStyleSheet(f"color: {palette().danger};")
        btn.setCursor(Qt.PointingHandCursor)
        return btn

    def _card(self) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame(self.body)
        card.setObjectName("Card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 11, 12, 11)
        layout.setSpacing(8)
        self.vbox.addWidget(card)
        return card, layout

    def _file_card(self, session) -> None:
        card, layout = self._card()
        top = QHBoxLayout()
        ic = QLabel(card)
        ic.setPixmap(icons.pixmap("file-text", 26, palette().accent))
        ic.setFixedWidth(30)
        top.addWidget(ic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = EllipsisLabel(session.display_name, card)
        name.setStyleSheet("font-weight: 600;")
        path = EllipsisLabel(short_path(session.display_path, 42), card)
        path.setObjectName("Faint")
        path.setStyleSheet("font-size: 11px;")
        col.addWidget(name)
        col.addWidget(path)
        top.addLayout(col, 1)
        layout.addLayout(top)
        tags = QHBoxLayout()
        tags.setSpacing(5)
        if session.is_modified:
            tags.addWidget(Badge("Unsaved", accent=True, parent=card))
        if session.is_encrypted:
            tags.addWidget(Badge("Protected", parent=card))
        try:
            signed = bool(session.engine.signature_fields())
        except Exception:
            signed = False
        if signed:
            tags.addWidget(Badge("Signed", parent=card))
        tags.addStretch(1)
        layout.addLayout(tags)

    # --------------------------------------------------------------- document
    def show_document(self, session, page: int = 0) -> None:
        self._session = session
        self._context = "document"
        self._annotation = None
        self._page = page
        self._building = True
        self._clear()
        self._title.setText("Document")
        if session is None:
            self._empty("Open a document to see its properties.")
            self._building = False
            return
        self._file_card(session)
        self._add_section("At a glance")
        card, layout = self._card()
        try:
            metadata = session.metadata()
            size = session.path.stat().st_size if session.path.exists() else 0
        except Exception:
            metadata = None
            size = 0
        self._add_row(layout, "Pages", str(session.page_count))
        pw, ph = session.page_size(min(page, session.page_count - 1))
        self._add_row(layout, "Page size", f"{pw:.0f} × {ph:.0f} pt")
        self._add_row(layout, "File size", human_size(size))
        self._add_row(layout, "Format", metadata.format if metadata else "PDF")
        self._add_row(layout, "Encryption", "AES / password protected" if session.is_encrypted else "None")
        self._add_row(layout, "Page", f"{page + 1} of {session.page_count}")

        self._add_section("Metadata")
        card2, layout2 = self._card()
        if metadata is not None:
            self._add_row(layout2, "Title", metadata.title)
            self._add_row(layout2, "Author", metadata.author)
            self._add_row(layout2, "Subject", metadata.subject)
            self._add_row(layout2, "Keywords", metadata.keywords)
            self._add_row(layout2, "Created", pdf_date(metadata.creation_date))
            self._add_row(layout2, "Modified", pdf_date(metadata.mod_date))
            self._add_row(layout2, "Producer", metadata.producer)
        edit = self._button("Edit document details…")
        edit.clicked.connect(self.editMetadataRequested)
        layout2.addSpacing(2)
        layout2.addWidget(edit)
        hint = QLabel("Document contents stay on this device.", self.body)
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.vbox.addWidget(hint)
        self.vbox.addStretch(1)
        self._building = False

    # -------------------------------------------------------------- annotation
    def show_annotation(self, info: AnnotationInfo) -> None:
        self._context = "annotation"
        self._annotation = info
        self._building = True
        self._clear()
        self._title.setText("Annotation")
        card, layout = self._card()
        top = QHBoxLayout()
        ic = QLabel(card)
        ic.setPixmap(icons.pixmap(info.icon_name, 18, palette().accent))
        top.addWidget(ic)
        title = QLabel(f"{info.type_name}", card)
        title.setStyleSheet("font-weight: 600;")
        top.addWidget(title, 1)
        top.addWidget(Badge(f"Page {info.page + 1}", parent=card))
        layout.addLayout(top)
        self._add_row(layout, "Author", info.author or "You")
        created = pdf_date(info.created)
        if created:
            self._add_row(layout, "Created", created)
        color = info.color or (0.96, 0.75, 0.26)
        swatch_row = QHBoxLayout()
        key = QLabel("Colour", card)
        key.setObjectName("Faint")
        key.setFixedWidth(93)
        swatch = QPushButton(card)
        swatch.setFixedSize(24, 20)
        swatch.setCursor(Qt.PointingHandCursor)
        qc = QColor.fromRgbF(*color)
        swatch.setStyleSheet(
            f"background: {qc.name()}; border: 1px solid {palette().border_strong}; border-radius: 4px;"
        )
        swatch.setToolTip("Change annotation colour")
        swatch.clicked.connect(lambda: self._pick_annotation_color())
        swatch_row.addWidget(key)
        swatch_row.addWidget(swatch)
        swatch_row.addStretch(1)
        layout.addLayout(swatch_row)
        self._add_section("Comment")
        self._content = QPlainTextEdit(self.body)
        self._content.setPlainText(info.content)
        self._content.setPlaceholderText("Add a note or reply…")
        self._content.setMinimumHeight(112)
        self.vbox.addWidget(self._content)
        save = self._button("Save comment", primary=True)
        save.clicked.connect(self._save_annotation)
        delete = self._button("Delete annotation", danger=True)
        delete.clicked.connect(
            lambda: self.annotationDeleteRequested.emit(info.page, info.xref)
        )
        row = QHBoxLayout()
        row.addWidget(save)
        row.addWidget(delete)
        self.vbox.addLayout(row)
        hint = QLabel("Markup annotations are stored in the PDF when you save.", self.body)
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.vbox.addWidget(hint)
        self.vbox.addStretch(1)
        self._building = False

    def _pick_annotation_color(self) -> None:
        if self._annotation is None:
            return
        current = self._annotation.color or (0.96, 0.75, 0.26)
        initial = QColor.fromRgbF(*current)
        color = QColorDialog.getColor(initial, self, "Annotation colour")
        if color.isValid():
            self.annotationColorRequested.emit(
                self._annotation.page, self._annotation.xref, (color.redF(), color.greenF(), color.blueF())
            )

    def _save_annotation(self) -> None:
        if self._annotation is None:
            return
        self.annotationUpdateRequested.emit(
            self._annotation.page, self._annotation.xref, self._content.toPlainText()
        )

    def update_annotation(self, info: AnnotationInfo) -> None:
        self._annotation = info
        if self._context == "annotation":
            self._title.setText("Annotation")
            if hasattr(self, "_content"):
                self._content.setPlainText(info.content)

    # ------------------------------------------------------------------- forms
    def show_forms(self, session, focus_page: int = 0) -> None:
        self._session = session
        self._context = "forms"
        self._annotation = None
        self._page = focus_page
        self._building = True
        self._clear()
        self._title.setText("Fill & Sign")
        if session is None:
            self._empty("Open a document to fill forms.")
            self._building = False
            return
        try:
            fields = session.form_fields()
        except Exception as exc:
            self._empty(str(exc))
            self._building = False
            return
        if not fields:
            self._empty(
                "This PDF has no interactive form fields.\n\n"
                "Use the Comment tools for notes, or Fill & Sign to place a signature appearance."
            )
            self._building = False
            return
        self._add_section(f"{len(fields)} form field{'s' if len(fields) != 1 else ''}")
        hint = QLabel("Changes are written to the document when you save.", self.body)
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        self.vbox.addWidget(hint)
        current_page = -2
        layout = None
        for field in fields:
            if field.page != current_page:
                current_page = field.page
                page_row = QHBoxLayout()
                label = SectionLabel(f"Page {field.page + 1}", self.body)
                page_row.addWidget(label)
                page_row.addStretch(1)
                go = icon_button("arrow-up", "Show page", size=12, button_size=22)
                go.clicked.connect(lambda _=False, p=field.page: self.pageRequested.emit(p))
                page_row.addWidget(go)
                self.vbox.addLayout(page_row)
                card, layout = self._card()
            if layout is None:
                card, layout = self._card()
            self._form_field_widget(layout, field)
        self.vbox.addStretch(1)
        self._building = False

    def _form_field_widget(self, layout, field: FormFieldInfo) -> None:
        label_row = QHBoxLayout()
        name = QLabel(field.label or field.name or "Field", self.body)
        name.setWordWrap(True)
        name.setStyleSheet("font-weight: 500;")
        label_row.addWidget(name, 1)
        if field.required:
            req = Badge("Required", accent=True, parent=self.body)
            label_row.addWidget(req)
        layout.addLayout(label_row)
        type_label = QLabel(field.field_type, self.body)
        type_label.setObjectName("Faint")
        type_label.setStyleSheet("font-size: 10px;")
        layout.addWidget(type_label)

        if field.is_signature:
            row = QHBoxLayout()
            status = QLabel("Signature field — no cryptographic validation", self.body)
            status.setObjectName("Hint")
            status.setWordWrap(True)
            row.addWidget(status, 1)
            place = self._button("Place appearance")
            place.setEnabled(not field.read_only)
            place.clicked.connect(
                lambda _=False, p=field.page: self.signaturePlacementRequested.emit(p)
            )
            row.addWidget(place)
            layout.addLayout(row)
        elif field.field_type in ("CheckBox",):
            check = QCheckBox(self.body)
            check.setAccessibleName(field.label or field.name or "Checkbox")
            check.setToolTip("Checked")
            value = field.value
            check.setChecked(bool(value) and str(value).lower() not in ("off", "false", "0"))
            check.setEnabled(not field.read_only)
            check.clicked.connect(
                lambda checked, f=field: self._emit_form(f, bool(checked))
            )
            layout.addWidget(check)
            self._form_widgets[(field.page, field.name)] = check
        elif field.field_type in ("ComboBox", "ListBox") and field.choices:
            combo = QComboBox(self.body)
            combo.addItems(list(field.choices))
            current = "" if field.value is None else str(field.value)
            idx = combo.findText(current)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            combo.setEnabled(not field.read_only)
            combo.activated.connect(
                lambda _i, c=combo, f=field: self._emit_form(f, c.currentText())
            )
            layout.addWidget(combo)
            self._form_widgets[(field.page, field.name)] = combo
        elif field.field_type in ("RadioButton", "Button"):
            check = QCheckBox(self.body)
            check.setAccessibleName(field.label or field.name or "Option")
            check.setToolTip("Selected")
            check.setChecked(bool(field.value) and str(field.value).lower() not in ("off", "false", "0"))
            check.setEnabled(not field.read_only)
            check.clicked.connect(lambda checked, f=field: self._emit_form(f, bool(checked)))
            layout.addWidget(check)
            self._form_widgets[(field.page, field.name)] = check
        elif field.multiline:
            edit = QPlainTextEdit(self.body)
            edit.setPlainText("" if field.value is None else str(field.value))
            edit.setMaximumHeight(76)
            edit.setEnabled(not field.read_only)
            apply_btn = self._button("Apply text")
            apply_btn.setEnabled(not field.read_only)
            apply_btn.clicked.connect(
                lambda _=False, e=edit, f=field: self._emit_form(f, e.toPlainText())
            )
            layout.addWidget(edit)
            layout.addWidget(apply_btn, 0, Qt.AlignRight)
            self._form_widgets[(field.page, field.name)] = edit
        else:
            edit = QLineEdit(self.body)
            edit.setText("" if field.value is None else str(field.value))
            edit.setPlaceholderText("Enter a value")
            edit.setEnabled(not field.read_only)
            edit.editingFinished.connect(
                lambda e=edit, f=field: self._emit_form(f, e.text())
            )
            layout.addWidget(edit)
            self._form_widgets[(field.page, field.name)] = edit

    def update_forms(self, session) -> None:
        """Reflect external form changes without rebuilding focused editors."""
        if session is None or self._context != "forms":
            return
        try:
            fields = session.form_fields()
        except Exception:
            return
        self._building = True
        try:
            for field in fields:
                widget = self._form_widgets.get((field.page, field.name))
                if widget is None or widget.hasFocus():
                    continue
                value = field.value
                if isinstance(widget, QCheckBox):
                    checked = bool(value) and str(value).lower() not in ("off", "false", "0")
                    if widget.isChecked() != checked:
                        widget.setChecked(checked)
                elif isinstance(widget, QComboBox):
                    text = "" if value is None else str(value)
                    index = widget.findText(text)
                    if index >= 0 and widget.currentIndex() != index:
                        widget.setCurrentIndex(index)
                elif isinstance(widget, QPlainTextEdit):
                    text = "" if value is None else str(value)
                    if widget.toPlainText() != text:
                        widget.setPlainText(text)
                elif isinstance(widget, QLineEdit):
                    text = "" if value is None else str(value)
                    if widget.text() != text:
                        widget.setText(text)
        finally:
            self._building = False

    def _emit_form(self, field: FormFieldInfo, value) -> None:
        if self._building:
            return
        self.formValueChanged.emit(field.page, field.name, value)

    # ------------------------------------------------------------------ states
    def _empty(self, text: str) -> None:
        wrapper = QWidget(self.body)
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(4, 26, 4, 10)
        icon = QLabel(wrapper)
        icon.setPixmap(icons.pixmap("file-search", 30, palette().faint))
        icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon)
        label = QLabel(text, wrapper)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignCenter)
        label.setObjectName("Hint")
        layout.addWidget(label)
        self.vbox.addWidget(wrapper)

    def show_empty(self, context: str = "Read") -> None:
        self._context = "empty"
        self._building = True
        self._clear()
        self._title.setText("Properties")
        self._empty(f"No selection.\n\nSelect an annotation in {context} to inspect it here.")
        self.vbox.addStretch(1)
        self._building = False

    def refresh_document_page(self, page: int) -> None:
        if self._context == "document" and self._session is not None:
            self.show_document(self._session, page)

    def refresh_theme(self) -> None:
        self._close_btn.setIcon(icons.icon("x"))
        if self._context == "document" and self._session is not None:
            self.show_document(self._session, getattr(self, "_page", 0))
        elif self._context == "forms" and self._session is not None:
            self.show_forms(self._session, getattr(self, "_page", 0))
        elif self._context == "annotation" and self._annotation is not None:
            self.show_annotation(self._annotation)
        elif self._context == "empty":
            self.show_empty()
        elif self._session is None:
            self.show_empty()
