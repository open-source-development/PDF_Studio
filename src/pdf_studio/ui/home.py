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

"""Home screen: open, recent documents, and guided quick tools."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pdf_studio import icons
from pdf_studio.services.document_import import can_import
from pdf_studio.storage.recent import RecentFile
from pdf_studio.theme import palette
from pdf_studio.ui.widgets import HDivider, RecentRow, SectionLabel, ToolTile

QUICK_TOOLS = [
    ("merge", "merge", "Merge PDFs", "Combine several PDFs into one file"),
    ("split", "split", "Split PDF", "By page ranges or one file per page"),
    ("compress", "file-output", "Compress", "Shrink file size while keeping quality"),
    ("import", "file-up", "Import to PDF", "Word, Excel, PowerPoint, text and images"),
    ("export", "file-output", "Export", "To Word, Excel, PowerPoint and HTML"),
    ("to_images", "image", "PDF to Images", "Save each page as PNG or JPEG"),
    ("images_to_pdf", "file-plus", "Images to PDF", "Combine images into a single PDF"),
    ("ocr", "scan-text", "OCR Scan", "Make scans searchable and selectable"),
    ("organize", "grid-2x2", "Organize Pages", "Reorder, rotate, insert or delete pages"),
    ("fill", "signature", "Fill & Sign", "Fill forms and add signatures"),
    ("watermark", "stamp", "Watermark", "Stamp text or an image on every page"),
    ("page_numbers", "type", "Page Numbers", "Custom position, format and start number"),
    ("protect", "lock", "Protect", "Add passwords and set permissions"),
    ("unlock", "unlock", "Unlock PDF", "Remove a known password from the file"),
    ("redact", "shield", "Redact", "Permanently remove sensitive content"),
    ("compare", "git-compare", "Compare", "Review two versions side by side"),
]


class DropZone(QFrame):
    browseRequested = Signal()
    filesDropped = Signal(list)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("HomeDrop")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(100)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 14, 22, 14)
        layout.setSpacing(16)
        icon = QLabel(self)
        icon.setPixmap(icons.pixmap("folder-open", 30, palette().accent))
        icon.setFixedSize(40, 40)
        icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        title = QLabel("Drop PDFs or documents here", self)
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        subtitle = QLabel(
            "Open PDFs, or turn Word, Excel, PowerPoint, text and images into PDF",
            self,
        )
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        col.addWidget(title)
        col.addWidget(subtitle)
        layout.addLayout(col, 1)
        browse = QPushButton("Browse files", self)
        browse.setObjectName("Primary")
        browse.setCursor(Qt.PointingHandCursor)
        browse.clicked.connect(self.browseRequested)
        layout.addWidget(browse)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            # The button handles its own clicks; clicking the surrounding area browses.
            child = self.childAt(event.position().toPoint())
            if child is None or not isinstance(child, QPushButton):
                self.browseRequested.emit()
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if any(
                p.lower().endswith(".pdf") or can_import(p) for p in paths
            ):
                self.setProperty("dragActive", True)
                self.style().unpolish(self)
                self.style().polish(self)
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self.setProperty("dragActive", False)
        self.style().unpolish(self)
        self.style().polish(self)
        paths = [
            u.toLocalFile()
            for u in event.mimeData().urls()
            if u.isLocalFile()
            and (u.toLocalFile().lower().endswith(".pdf") or can_import(u.toLocalFile()))
        ]
        if paths:
            self.filesDropped.emit(paths)
            event.acceptProposedAction()


class HomeView(QScrollArea):
    openRequested = Signal()
    openPathsRequested = Signal(list)
    importRequested = Signal()
    quickToolRequested = Signal(str)
    removeRecentRequested = Signal(str)
    pinRecentRequested = Signal(str)
    clearRecentRequested = Signal()

    RECENT_BOX_MAX_HEIGHT = 308
    RECENT_BOX_MIN_HEIGHT = 84
    RECENT_BOX_WIDTH = 400
    RECENT_COLUMNS = 4
    RECENT_COLUMN_WIDTH = 140
    WIDE_LOWER_MIN_WIDTH = 1224
    WIDE_COLUMNS = 4
    MEDIUM_COLUMNS = 3
    NARROW_COLUMNS = 2
    TILE_HEIGHT = 88
    COMPACT_TILE_HEIGHT = 88
    COMPACT_HEIGHT = 680
    CONTENT_MAX_WIDTH = 1280

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("HomeScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._recent: list[RecentFile] = []
        self._compact: bool | None = None
        self._tile_height = self.TILE_HEIGHT
        self._laid_out = False

        page = QWidget(self)
        page.setObjectName("HomeCanvas")
        outer = QHBoxLayout(page)
        outer.setContentsMargins(32, 18, 32, 24)
        outer.addStretch(1)
        content = QWidget(page)
        content.setMaximumWidth(self.CONTENT_MAX_WIDTH)
        content.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        v = QVBoxLayout(content)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(14)
        outer.addWidget(content, 100)
        outer.addStretch(1)
        self.setWidget(page)
        self._outer = outer
        self._v = v

        # Hero
        hero = QWidget(content)
        hv = QVBoxLayout(hero)
        hv.setContentsMargins(0, 0, 0, 0)
        hv.setSpacing(4)
        eyebrow = QLabel("ALL-IN-ONE PDF STUDIO", hero)
        eyebrow.setObjectName("SmallCaps")
        hv.addWidget(eyebrow)
        hv.addSpacing(7)
        title = QLabel("Your documents, in focus.", hero)
        title.setObjectName("HeroTitle")
        title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        hv.addWidget(title)
        subtitle = QLabel(
            "Open, review, edit, sign and protect PDFs in one focused workspace. "
            "Files stay on this device unless you share them.",
            hero,
        )
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        subtitle.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        subtitle.setStyleSheet("font-size: 14px;")
        hv.addWidget(subtitle)
        v.addWidget(hero)
        self._hero = hero
        self._hero_layout = hv
        self._hero_title = title

        drop = DropZone(content)
        drop.browseRequested.connect(self.openRequested)
        drop.filesDropped.connect(self.openPathsRequested)
        v.addWidget(drop)
        self._drop = drop

        actions = QHBoxLayout()
        actions.setSpacing(8)
        open_btn = QPushButton(icons.icon("file-down", color=palette().accent), "  Open from disk…", content)
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self.openRequested)
        actions.addWidget(open_btn)
        import_btn = QPushButton(icons.icon("file-up", color=palette().accent), "  Import to PDF…", content)
        import_btn.setCursor(Qt.PointingHandCursor)
        import_btn.clicked.connect(self.importRequested)
        actions.addWidget(import_btn)
        actions.addStretch(1)
        self._tip = QLabel("Ctrl O to open  ·  Ctrl F to search inside a document", content)
        self._tip.setObjectName("Hint")
        actions.addWidget(self._tip)
        v.addLayout(actions)
        self._actions = actions

        v.addWidget(HDivider(content))

        # Recent documents
        self._recent_header = QWidget(content)
        recent_header = QHBoxLayout(self._recent_header)
        recent_header.setContentsMargins(0, 0, 0, 0)
        recent_header.addWidget(SectionLabel("Recent documents", self._recent_header))
        self._recent_count = QLabel("", self._recent_header)
        self._recent_count.setObjectName("Hint")
        recent_header.addWidget(self._recent_count)
        recent_header.addStretch(1)
        clear = QPushButton("Clear history", self._recent_header)
        clear.setObjectName("Quiet")
        clear.setCursor(Qt.PointingHandCursor)
        clear.clicked.connect(self.clearRecentRequested)
        recent_header.addWidget(clear)

        # Keep the list in a fixed-height card with its own scrollbar so a long
        # history never pushes the quick tools below the fold.
        self._recent_scroll = QScrollArea(content)
        self._recent_scroll.setObjectName("Card")
        self._recent_scroll.setWidgetResizable(True)
        self._recent_scroll.setFrameShape(QFrame.NoFrame)
        self._recent_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._recent_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._recent_scroll.setMaximumHeight(self.RECENT_BOX_MAX_HEIGHT)
        self._recent_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._recent_scroll.viewport().setAutoFillBackground(False)
        self._recent_container = QWidget(self._recent_scroll)
        self._recent_container.setStyleSheet("background: transparent;")
        self._recent_layout = QVBoxLayout(self._recent_container)
        self._recent_layout.setContentsMargins(6, 6, 6, 6)
        self._recent_layout.setSpacing(4)
        self._recent_scroll.setWidget(self._recent_container)

        # Quick tools
        self._tools_header = QWidget(content)
        qt_header = QHBoxLayout(self._tools_header)
        qt_header.setContentsMargins(0, 0, 0, 0)
        qt_header.addWidget(SectionLabel("Quick tools", self._tools_header))
        qt_header.addStretch(1)
        more = QLabel(f"{len(QUICK_TOOLS)} workflows for everyday documents", self._tools_header)
        more.setObjectName("Hint")
        qt_header.addWidget(more)

        self._grid = QWidget(content)
        self._grid_layout = QGridLayout(self._grid)
        self._grid_layout.setContentsMargins(0, 0, 0, 0)
        self._grid_layout.setHorizontalSpacing(10)
        self._grid_layout.setVerticalSpacing(10)
        self._tiles: list[ToolTile] = []
        for key, icon_name, name, desc in QUICK_TOOLS:
            tile = ToolTile(icon_name, name, desc, self._grid)
            tile.setFixedHeight(self.TILE_HEIGHT)
            tile.clicked.connect(lambda k=key: self.quickToolRequested.emit(k))
            self._tiles.append(tile)
        self._columns = 0
        self._reflow_tiles(4)

        # Recents and tools sit side by side when there is room, which keeps
        # both visible at common laptop and desktop resolutions. On narrow
        # windows they stack and the home page scrolls.
        self._lower = QWidget(content)
        self._lower_layout = QGridLayout(self._lower)
        self._lower_layout.setContentsMargins(0, 0, 0, 0)
        self._lower_layout.setHorizontalSpacing(16)
        self._lower_layout.setVerticalSpacing(10)
        v.addWidget(self._lower)
        self._wide_lower: bool | None = None
        self._apply_density(False)
        self._reflow_lower(True)
        v.addStretch(1)

    def _apply_density(self, compact: bool) -> None:
        """Tighten the page on short screens so the tools stay above the fold."""
        if compact == self._compact:
            return
        self._compact = compact
        if compact:
            self._outer.setContentsMargins(24, 12, 24, 16)
            self._v.setSpacing(10)
            self._hero_layout.setSpacing(2)
            self._drop.setFixedHeight(84)
            self._grid_layout.setVerticalSpacing(8)
            self._grid_layout.setHorizontalSpacing(8)
            self._tip.hide()
        else:
            self._outer.setContentsMargins(32, 18, 32, 24)
            self._v.setSpacing(14)
            self._hero_layout.setSpacing(4)
            self._drop.setFixedHeight(100)
            self._grid_layout.setVerticalSpacing(10)
            self._grid_layout.setHorizontalSpacing(10)
            self._tip.show()
        height = self.COMPACT_TILE_HEIGHT if compact else self.TILE_HEIGHT
        self._tile_height = height
        for tile in self._tiles:
            tile.setFixedHeight(height)
        self._hero_title.setProperty("compact", compact)
        self._hero_title.style().unpolish(self._hero_title)
        self._hero_title.style().polish(self._hero_title)
        self._resize_recent_box()
        self._pin_grid_height()

    def scroll_to_top(self) -> None:
        self.verticalScrollBar().setValue(0)

    def set_recent(self, files: list[RecentFile]) -> None:
        self._recent = list(files)
        if not files:
            self._recent_count.setText("")
        elif len(files) == 1:
            self._recent_count.setText("1 document")
        else:
            self._recent_count.setText(f"{len(files)} documents")
        # Clear existing widgets from the layout
        while self._recent_layout.count():
            item = self._recent_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()

        if not files:
            empty = QWidget(self._recent_container)
            layout = QHBoxLayout(empty)
            layout.setContentsMargins(18, 18, 18, 18)
            icon = QLabel(empty)
            icon.setPixmap(icons.pixmap("book-open", 22, palette().faint))
            layout.addWidget(icon)
            text = QLabel("No recent documents yet. Open a PDF to get started.", empty)
            text.setObjectName("Hint")
            layout.addWidget(text)
            layout.addStretch(1)
            self._recent_layout.addWidget(empty)
            self._recent_scroll.setFixedHeight(self.tile_count_height(0))
            self._invalidate_ancestors()
            return

        # One row per file, newest first. Opening another file inserts it at
        # the top and pushes every existing row down by one.
        for entry in files:
            row = RecentRow(
                entry.path,
                entry.name,
                f"{Path(entry.parent).name}  ·  {entry.when}",
                pinned=entry.pinned,
                pages=entry.page_count,
            )
            row.openRequested.connect(lambda path: self.openPathsRequested.emit([path]))
            row.removeRequested.connect(self.removeRecentRequested)
            row.pinRequested.connect(self.pinRecentRequested)
            self._recent_layout.addWidget(row)

        # Grow with the list, then cap and scroll so the tools never disappear.
        self._recent_scroll.setFixedHeight(self.tile_count_height(len(files)))
        self._invalidate_ancestors()

    def _resize_recent_box(self) -> None:
        self._recent_scroll.setFixedHeight(self.tile_count_height(len(self._recent)))
        self._invalidate_ancestors()

    def _grid_content_height(self) -> int:
        """Height the tool grid needs for its current number of rows."""
        if self._columns <= 0 or not self._tiles:
            return 0
        rows = -(-len(self._tiles) // self._columns)
        spacing = self._grid_layout.verticalSpacing()
        return rows * self._tile_height + (rows - 1) * spacing

    def _invalidate_ancestors(self) -> None:
        """Ask the layouts above a resized widget to be solved again.

        The home page is the widget of a scroll area, so the height of the
        page, and with it the grid, is decided by the layouts above it.  A
        widget whose size hint changes has to travel that whole chain before
        the next pass, otherwise the outer layouts reuse the height they
        solved for before the change.
        """
        if not hasattr(self, "_lower"):
            return
        for widget in (self._lower, self._lower.parentWidget(), self.widget()):
            if widget is not None:
                widget.updateGeometry()

    def _pin_grid_height(self) -> None:
        """Hold the tool grid at the height its rows need.

        The column count and the tile height both change while the window is
        being resized, and Qt solves the layouts above the grid from inside
        that very resize.  Restructuring a layout at that moment leaves it
        solved against the grid's previous height, which squeezes every tile
        onto a single row and stacks them on top of each other.  Publishing a
        minimum height for the grid makes that impossible: a layout never
        hands out less than the minimum, and the re-solve happens at the
        right size.
        """
        if not hasattr(self, "_lower"):
            return
        self._grid.setMinimumHeight(self._grid_content_height())
        self._invalidate_ancestors()

    def _reflow_tiles(self, columns: int) -> None:
        columns = max(1, min(columns, self.WIDE_COLUMNS))
        if columns == self._columns:
            return
        self._columns = columns
        # Detach the tiles without reparenting them.  Re-adding a widget that
        # was pulled out of a layout Qt is currently resolving is what used to
        # leave the grid collapsed, so the tiles simply stay children of the
        # grid and are placed at their new cell instead.
        while self._grid_layout.count():
            self._grid_layout.takeAt(0)
        for index, tile in enumerate(self._tiles):
            self._grid_layout.addWidget(tile, index // columns, index % columns)
        for column in range(self.WIDE_COLUMNS):
            self._grid_layout.setColumnStretch(column, 1 if column < columns else 0)
        for tile in self._tiles:
            tile.show()
        self._pin_grid_height()

    def _columns_for_width(self, width: int) -> int:
        if width >= 900:
            return self.WIDE_COLUMNS
        if width >= 700:
            return self.MEDIUM_COLUMNS
        return self.NARROW_COLUMNS

    def _reflow_lower(self, wide: bool) -> None:
        if wide == self._wide_lower:
            return
        self._wide_lower = wide
        while self._lower_layout.count():
            self._lower_layout.takeAt(0)
        for column in range(2):
            self._lower_layout.setColumnStretch(column, 0)
        if wide:
            self._recent_scroll.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            self._recent_scroll.setFixedWidth(self.RECENT_BOX_WIDTH)
            self._lower_layout.addWidget(self._recent_header, 0, 0)
            self._lower_layout.addWidget(self._tools_header, 0, 1)
            self._lower_layout.addWidget(self._recent_scroll, 1, 0, Qt.AlignTop)
            self._lower_layout.addWidget(self._grid, 1, 1)
            self._lower_layout.setColumnStretch(1, 1)
        else:
            self._recent_scroll.setMinimumWidth(0)
            self._recent_scroll.setMaximumWidth(16777215)
            self._recent_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self._lower_layout.addWidget(self._recent_header, 0, 0, 1, 2)
            self._lower_layout.addWidget(self._recent_scroll, 1, 0, 1, 2)
            self._lower_layout.addWidget(self._tools_header, 2, 0, 1, 2)
            self._lower_layout.addWidget(self._grid, 3, 0, 1, 2)
            self._lower_layout.setColumnStretch(0, 1)
        self._invalidate_ancestors()

    def _refresh_layout(self) -> None:
        width = self.viewport().width()
        height = self.viewport().height()
        self._apply_density(height < self.COMPACT_HEIGHT)
        wide = width >= self.WIDE_LOWER_MIN_WIDTH
        self._reflow_lower(wide)
        self._reflow_tiles(
            self.WIDE_COLUMNS if wide else self._columns_for_width(width)
        )

    def tile_count_height(self, num_tiles: int) -> int:
        """Fixed height for the recent list: one 56px row per file, capped."""
        if num_tiles <= 0:
            return self.RECENT_BOX_MIN_HEIGHT
        # 6px container margins top/bottom, 4px between rows.
        wanted = 12 + num_tiles * RecentRow.ROW_HEIGHT + (num_tiles - 1) * 4
        return max(self.RECENT_BOX_MIN_HEIGHT, min(self.RECENT_BOX_MAX_HEIGHT, wanted))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._laid_out:
            self._laid_out = True
            QTimer.singleShot(0, self._refresh_layout)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not hasattr(self, "_wide_lower"):
            return
        self._refresh_layout()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if any(p.lower().endswith(".pdf") or can_import(p) for p in paths):
                event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        paths = [
            u.toLocalFile()
            for u in event.mimeData().urls()
            if u.isLocalFile()
            and (u.toLocalFile().lower().endswith(".pdf") or can_import(u.toLocalFile()))
        ]
        if paths:
            self.openPathsRequested.emit(paths)
            event.acceptProposedAction()
