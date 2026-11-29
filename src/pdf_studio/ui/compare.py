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

"""Visual and textual comparison results dialog."""

from __future__ import annotations

import html as html_module

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from pdf_studio.services.compare import ComparisonResult, PageComparison
from pdf_studio.theme import palette
from pdf_studio.ui.dialogs import BaseDialog
from pdf_studio.ui.widgets import Badge, EllipsisLabel, SectionLabel, icon_button

_STATUS_LABELS = {
    "same": "Same",
    "changed": "Changed",
    "left_only": "Only in first",
    "right_only": "Only in second",
}


def _plain() -> QColor:
    return QColor(palette().text)


def _segments_html(
    segments: tuple[tuple[str, str], ...],
    *,
    missing: str,
    no_text: str,
) -> str:
    p = palette()
    if missing:
        return (
            f'<div style="color:{p.faint}; font-style:italic; padding:14px;">'
            f"{html_module.escape(missing)}</div>"
        )
    if not segments or not any(text.strip() for _kind, text in segments):
        return (
            f'<div style="color:{p.faint}; font-style:italic; padding:14px;">'
            f"{html_module.escape(no_text)}</div>"
        )

    pieces: list[str] = []
    for kind, text in segments:
        escaped = html_module.escape(text).replace("\n", "<br/>")
        if not escaped:
            continue
        if kind == "del":
            pieces.append(
                f'<span style="background-color:{p.danger_soft}; color:{p.danger};">'
                f"<s>{escaped}</s></span>"
            )
        elif kind == "ins":
            pieces.append(
                f'<span style="background-color:{p.accent_soft}; color:{p.accent};">'
                f"{escaped}</span>"
            )
        else:
            pieces.append(escaped)
    return (
        f'<div style="font-family:\'DejaVu Sans Mono\',\'IBM Plex Mono\',monospace; '
        f'font-size:10pt; color:{p.text};">' + "".join(pieces) + "</div>"
    )


class _PreviewPane(QWidget):
    """A scrollable page preview that scales to the available width."""

    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        p = palette()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._title = SectionLabel(title, self)
        layout.addWidget(self._title)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.scroll.setStyleSheet(
            f"QScrollArea {{ background: {p.canvas}; border: 1px solid {p.border}; "
            f"border-radius: 7px; }}"
        )
        self.label = QLabel(self.scroll)
        self.label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.label.setWordWrap(True)
        self.label.setMargin(14)
        self.label.setStyleSheet(f"color: {p.faint};")
        self.label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.scroll.setWidget(self.label)
        layout.addWidget(self.scroll, 1)
        self._source: QPixmap | None = None
        self._scaled_width = 0
        self._placeholder = ""

    def set_preview(self, data: bytes | None, placeholder: str) -> None:
        self._source = None
        self._scaled_width = 0
        self._placeholder = placeholder
        if not data:
            self._show_placeholder(placeholder)
            return
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            self._show_placeholder("The page preview could not be loaded.")
            return
        self._source = pixmap
        self.label.setText("")
        self.label.setStyleSheet("")
        self._rescale()

    def _show_placeholder(self, message: str) -> None:
        self.label.setPixmap(QPixmap())
        self.label.setText(message)
        self.label.setStyleSheet(f"color: {palette().faint}; padding: 20px;")
        self.label.setMinimumSize(0, 200)

    def _rescale(self) -> None:
        if self._source is None:
            return
        width = max(220, self.scroll.viewport().width() - 34)
        if abs(width - self._scaled_width) < 3:
            return
        self._scaled_width = width
        scaled = self._source.scaledToWidth(width, Qt.SmoothTransformation)
        self.label.setPixmap(scaled)
        self.label.setMinimumSize(scaled.width(), scaled.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rescale()


class CompareDialog(BaseDialog):
    """Show a page list, text differences, and rendered page previews."""

    def __init__(
        self,
        left_name: str,
        right_name: str,
        result: ComparisonResult,
        parent=None,
    ) -> None:
        subtitle = (
            "Pages are compared visually and by extracted text. "
            "This is a content review, not a signature, PDF/A, or accessibility validation."
        )
        if result.truncated:
            subtitle += f" Only the first {result.max_pages} pages were compared."
        super().__init__("Compare documents", subtitle, parent, width=1120)
        self._left_name = left_name or "First document"
        self._right_name = right_name or "Second document"
        self._result = result
        self._pages = list(result.pages)
        self._current_page: PageComparison | None = None
        self._showing_all = result.difference_count == 0

        self.setMinimumSize(940, 660)
        self.resize(1140, 800)
        self._build_header()
        self._build_body()

        if result.identical:
            self.add_cancel("Close")
        else:
            self.add_cancel("Close")
        self._rebuild_page_list()

    # ------------------------------------------------------------------ build
    def _build_header(self) -> None:
        row = QHBoxLayout()
        row.setSpacing(10)

        def file_block(caption: str, name: str) -> QVBoxLayout:
            column = QVBoxLayout()
            column.setSpacing(1)
            label = QLabel(caption.upper(), self)
            label.setObjectName("SmallCaps")
            column.addWidget(label)
            title = EllipsisLabel(name, self)
            title.setMinimumWidth(130)
            title.setStyleSheet("font-weight: 600;")
            column.addWidget(title)
            return column

        row.addLayout(file_block("First", self._left_name), 1)
        vs = QLabel("VS", self)
        vs.setObjectName("SmallCaps")
        vs.setAlignment(Qt.AlignCenter)
        row.addWidget(vs)
        row.addLayout(file_block("Second", self._right_name), 1)
        self.body.addLayout(row)

        summary = QHBoxLayout()
        summary.setSpacing(6)
        changed = self._result.changed_count
        added = self._result.added_count
        removed = self._result.removed_count
        unchanged = self._result.unchanged_count
        if self._result.difference_count == 0 and not self._result.truncated:
            summary.addWidget(Badge("No differences found", accent=True, parent=self))
        else:
            if changed:
                summary.addWidget(Badge(f"{changed} changed", accent=True, parent=self))
            if added:
                summary.addWidget(Badge(f"{added} only in second", parent=self))
            if removed:
                summary.addWidget(Badge(f"{removed} only in first", parent=self))
            if unchanged:
                summary.addWidget(Badge(f"{unchanged} unchanged", parent=self))
            if not changed and not added and not removed and unchanged:
                summary.addWidget(Badge("No page differences", accent=True, parent=self))
        summary.addStretch(1)
        count = QLabel(
            f"{self._result.left_pages} pages in first · "
            f"{self._result.right_pages} pages in second"
            + (
                f" · {self._result.comparable_pages} compared"
                if self._result.truncated
                else ""
            ),
            self,
        )
        count.setObjectName("Faint")
        summary.addWidget(count)
        self.body.addLayout(summary)

        divider = QFrame(self)
        divider.setObjectName("Divider")
        divider.setFixedHeight(1)
        self.body.addWidget(divider)

    def _build_body(self) -> None:
        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)

        # Page navigator -------------------------------------------------
        navigator = QFrame(self.splitter)
        navigator.setMinimumWidth(190)
        navigator.setMaximumWidth(270)
        layout = QVBoxLayout(navigator)
        layout.setContentsMargins(0, 0, 12, 0)
        layout.setSpacing(7)
        top = QHBoxLayout()
        top.setSpacing(4)
        top.addWidget(SectionLabel("Pages", navigator))
        top.addStretch(1)
        previous = icon_button("chevron-up", "Previous changed page", size=14, button_size=25)
        following = icon_button("chevron-down", "Next changed page", size=14, button_size=25)
        previous.setEnabled(self._result.difference_count > 0)
        following.setEnabled(self._result.difference_count > 0)
        previous.clicked.connect(lambda: self._step_change(-1))
        following.clicked.connect(lambda: self._step_change(1))
        top.addWidget(previous)
        top.addWidget(following)
        layout.addLayout(top)

        self.show_all = QCheckBox("Show unchanged pages", navigator)
        self.show_all.setChecked(self._showing_all)
        self.show_all.toggled.connect(self._on_show_all)
        layout.addWidget(self.show_all)

        self.page_list = QListWidget(navigator)
        self.page_list.setObjectName("ComparePageList")
        self.page_list.setUniformItemSizes(True)
        self.page_list.setAlternatingRowColors(False)
        self.page_list.currentItemChanged.connect(self._on_page_selected)
        layout.addWidget(self.page_list, 1)
        self.splitter.addWidget(navigator)

        # Result tabs ----------------------------------------------------
        self.tabs = QTabWidget(self.splitter)
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._build_text_tab(), "Text changes")
        self.tabs.addTab(self._build_preview_tab(), "Page previews")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.splitter.addWidget(self.tabs)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([215, 860])
        self.body.addWidget(self.splitter, 1)

    def _build_text_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 8, 0, 0)
        layout.setSpacing(8)
        self.text_splitter = QSplitter(Qt.Horizontal, page)
        self.text_splitter.setChildrenCollapsible(False)
        self.text_splitter.setHandleWidth(1)
        self.left_text_title, self.left_text = self._text_column(
            "First", self._left_name, self.text_splitter
        )
        self.right_text_title, self.right_text = self._text_column(
            "Second", self._right_name, self.text_splitter
        )
        self.text_splitter.setSizes([420, 420])
        layout.addWidget(self.text_splitter, 1)
        self.text_note = QLabel(
            "Deleted text is highlighted in the first column; added text in the second.",
            page,
        )
        self.text_note.setObjectName("Faint")
        layout.addWidget(self.text_note)
        return page

    def _text_column(self, caption: str, name: str, parent) -> tuple[QLabel, QTextBrowser]:
        p = palette()
        column = QWidget(parent)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        heading_row = QHBoxLayout()
        heading_row.setSpacing(6)
        heading = QLabel(caption.upper(), column)
        heading.setObjectName("SmallCaps")
        heading_row.addWidget(heading)
        title = EllipsisLabel(name, column)
        title.setObjectName("Faint")
        heading_row.addWidget(title, 1)
        layout.addLayout(heading_row)
        browser = QTextBrowser(column)
        browser.setOpenExternalLinks(False)
        browser.setReadOnly(True)
        browser.setFrameShape(QFrame.NoFrame)
        browser.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        browser.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        browser.document().setDocumentMargin(9)
        browser.setStyleSheet(
            f"QTextBrowser {{ background: {p.panel}; border: 1px solid {p.border}; "
            f"border-radius: 7px; color: {p.text}; selection-background-color: {p.accent}; }}"
        )
        layout.addWidget(browser, 1)
        return title, browser

    def _build_preview_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 8, 0, 0)
        layout.setSpacing(6)
        self.preview_splitter = QSplitter(Qt.Horizontal, page)
        self.preview_splitter.setChildrenCollapsible(False)
        self.preview_splitter.setHandleWidth(1)
        self.left_preview = _PreviewPane("FIRST", self.preview_splitter)
        self.right_preview = _PreviewPane("SECOND", self.preview_splitter)
        self.preview_splitter.addWidget(self.left_preview)
        self.preview_splitter.addWidget(self.right_preview)
        self.preview_splitter.setSizes([420, 420])
        layout.addWidget(self.preview_splitter, 1)
        self.preview_note = QLabel(
            "Previews are rendered for pages with differences. "
            "Unchanged pages are not re-rendered.",
            page,
        )
        self.preview_note.setObjectName("Faint")
        layout.addWidget(self.preview_note)
        return page

    # ------------------------------------------------------------------- state
    def _on_show_all(self, checked: bool) -> None:
        self._showing_all = checked
        self._rebuild_page_list()

    def _rebuild_page_list(self) -> None:
        selected_page = self._current_page.page if self._current_page is not None else 0
        visible = [page for page in self._pages if self._showing_all or page.is_different]
        if not visible and self._pages:
            visible = self._pages
        self.page_list.blockSignals(True)
        self.page_list.clear()
        selected_row = 0
        p = palette()
        for row, page in enumerate(visible):
            label = _STATUS_LABELS.get(page.status, "Changed")
            item = QListWidgetItem(f"Page {page.page + 1}   ·   {label}")
            item.setData(Qt.UserRole, page.page)
            item.setToolTip(f"{label}. {page.detail}.")
            if page.status == "changed":
                item.setForeground(QColor(p.accent))
            elif page.status in ("left_only", "right_only"):
                item.setForeground(QColor(p.danger if page.status == "left_only" else p.success))
            else:
                item.setForeground(QColor(p.faint))
            self.page_list.addItem(item)
            if page.page == selected_page:
                selected_row = row
        self.page_list.blockSignals(False)
        if visible:
            self.page_list.setCurrentRow(min(selected_row, len(visible) - 1))
            item = self.page_list.currentItem()
            if item is not None:
                self._show_page(item.data(Qt.UserRole))
        else:
            self._current_page = None

    def _on_page_selected(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        page_number = current.data(Qt.UserRole)
        if page_number is not None:
            self._show_page(int(page_number))

    def _page_at(self, index: int) -> PageComparison | None:
        for page in self._pages:
            if page.page == index:
                return page
        return None

    def _show_page(self, page_number: int) -> None:
        page = self._page_at(page_number)
        if page is None:
            return
        self._current_page = page
        self.left_text_title.setText(self._left_name)
        self.right_text_title.setText(self._right_name)
        self.left_text.setHtml(
            _segments_html(
                page.left_segments,
                missing=(
                    "This page does not exist in the first document."
                    if page.status == "right_only"
                    else ""
                ),
                no_text="No extractable text on this page.",
            )
        )
        self.right_text.setHtml(
            _segments_html(
                page.right_segments,
                missing=(
                    "This page does not exist in the second document."
                    if page.status == "left_only"
                    else ""
                ),
                no_text="No extractable text on this page.",
            )
        )

        if page.status == "same":
            self.left_preview.set_preview(
                None, "No visible changes on this page, so no preview was rendered."
            )
            self.right_preview.set_preview(
                None, "No visible changes on this page, so no preview was rendered."
            )
        else:
            self.left_preview.set_preview(
                page.left_preview,
                "This page does not exist in the first document."
                if page.status == "right_only"
                else "Preview unavailable.",
            )
            self.right_preview.set_preview(
                page.right_preview,
                "This page does not exist in the second document."
                if page.status == "left_only"
                else "Preview unavailable.",
            )

        title = f"Page {page.page + 1} of {max(self._result.left_pages, self._result.right_pages)}"
        if page.detail:
            self.text_note.setText(
                f"{title} · {page.detail}. "
                "Deleted text is highlighted in the first column; added text in the second."
            )
            self.preview_note.setText(f"{title} · {page.detail}.")

    def _step_change(self, delta: int) -> None:
        changes = [page for page in self._pages if page.is_different]
        if not changes:
            return
        current = self._current_page.page if self._current_page is not None else -1
        positions = [page.page for page in changes]
        if delta > 0:
            candidates = [value for value in positions if value > current]
            target = candidates[0] if candidates else positions[0]
        else:
            candidates = [value for value in positions if value < current]
            target = candidates[-1] if candidates else positions[-1]
        row = self._row_for_page(target)
        if row >= 0:
            self.page_list.setCurrentRow(row)
            self.page_list.scrollToItem(self.page_list.item(row))

    def _row_for_page(self, page_number: int) -> int:
        for row in range(self.page_list.count()):
            item = self.page_list.item(row)
            if item is not None and int(item.data(Qt.UserRole)) == page_number:
                return row
        return -1

    def _on_tab_changed(self, index: int) -> None:
        if index == 1:
            self._refresh_previews()

    def _refresh_previews(self) -> None:
        for pane in (self.left_preview, self.right_preview):
            pane._scaled_width = 0
            pane._rescale()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        from PySide6.QtCore import QTimer

        QTimer.singleShot(0, self._refresh_previews)


__all__ = ["CompareDialog"]
