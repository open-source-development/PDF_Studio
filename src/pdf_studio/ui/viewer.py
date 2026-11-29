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

"""Document canvas: pages, selection, annotation gestures, zoom and search highlights."""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pdf_studio import icons
from pdf_studio.core.document import DocumentSession
from pdf_studio.core.types import LinkInfo, SearchMatch, TextPage
from pdf_studio.services.render import RenderResult, RenderService
from pdf_studio.theme import palette

PAGE_MARGIN_X = 16
PAGE_MARGIN_TOP = 10
PAGE_MARGIN_BOTTOM = 22
STRIP_MARGIN_X = 24
STRIP_MARGIN_TOP = 18
STRIP_MARGIN_BOTTOM = 40
PAGE_GAP = 16

ZOOM_STEPS = [0.25, 0.33, 0.5, 0.67, 0.75, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0]

TOOL_HINTS = {
    "select": ("Select", "Drag to select text. Click a link when the pointer becomes a hand."),
    "hand": ("Pan", "Drag to move around the page."),
    "highlight": ("Highlight", "Drag across text to add a highlight."),
    "underline": ("Underline", "Drag across text to underline it."),
    "strikeout": ("Strikeout", "Drag across text to strike it out."),
    "note": ("Note", "Click to place a comment note."),
    "ink": ("Draw", "Drag to draw freehand ink."),
    "rect": ("Rectangle", "Drag to draw a rectangle annotation."),
    "stamp": ("Stamp", "Click to place the selected stamp."),
    "textbox": ("Text box", "Click and drag to place a text annotation."),
    "text": ("Add text", "Click to insert text content on the page."),
    "edittext": ("Edit text", "Click existing text to rewrite it in place."),
    "image": ("Image", "Click to place an image on the page."),
    "signature": ("Signature", "Click to place your signature appearance."),
    "redact": ("Redact", "Drag across text you want to permanently remove."),
}


@dataclass
class Selection:
    page: int
    text: str
    quads: list[tuple[float, float, float, float]]
    rects: list[QRectF]


class PageWidget(QWidget):
    needsRender = Signal(int)
    pageFocused = Signal(int)
    selectionChanged = Signal(int, str, object)
    markupRequested = Signal(int, object, str)
    inkRequested = Signal(int, object)
    rectRequested = Signal(int, object)
    stampRequested = Signal(int, float, float)
    noteRequested = Signal(int, float, float)
    textboxRequested = Signal(int, float, float)
    textRequested = Signal(int, float, float)
    editTextRequested = Signal(int, float, float)
    signatureRequested = Signal(int, float, float)
    imageRequested = Signal(int, float, float)
    redactionRequested = Signal(int, object)
    linkActivated = Signal(str)
    internalLink = Signal(int)
    zoomRequested = Signal(int)
    annotationContext = Signal(int, float, float)

    def __init__(
        self,
        index: int,
        page_size: tuple[float, float],
        viewer: "DocumentViewer",
    ) -> None:
        super().__init__(viewer)
        self.index = index
        self.page_size = page_size
        self.viewer = viewer
        self.zoom = 1.0
        self.tool = "select"
        self.color = (0.96, 0.75, 0.26)
        self.stamp_name = "Approved"
        self.image: QImage | None = None
        self._token = -1
        self._text: TextPage | None = None
        self._text_revision = -1
        self._sel_anchor: int | None = None
        self._sel_cursor: int | None = None
        self._dragging = False
        self._drag_start: QPointF | None = None
        self._drag_last: QPointF | None = None
        self._drag_origin: QPointF | None = None
        self._ink_points: list[QPointF] = []
        self._shape_rect: QRectF | None = None
        self._search_rects: list[tuple[float, float, float, float]] = []
        self._active_search: tuple[float, float, float, float] | None = None
        self._redaction_rects: list[tuple[float, float, float, float]] = []
        self._panning = False
        self._pan_start: QPointF | None = None
        self._links: list[LinkInfo] = []
        self._hover_link = False
        self._pending_selection = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setCursor(Qt.IBeamCursor)
        self.set_zoom(1.0)

    # ------------------------------------------------------------------ geometry
    def content_rect(self) -> QRectF:
        return QRectF(
            PAGE_MARGIN_X,
            PAGE_MARGIN_TOP,
            self.page_size[0] * self.zoom,
            self.page_size[1] * self.zoom,
        )

    def set_zoom(self, zoom: float) -> None:
        self.zoom = zoom
        cw = self.page_size[0] * zoom
        ch = self.page_size[1] * zoom
        self.setFixedSize(
            math.ceil(cw + PAGE_MARGIN_X * 2),
            math.ceil(ch + PAGE_MARGIN_TOP + PAGE_MARGIN_BOTTOM),
        )
        self._pending_selection = False
        self.update()

    def set_tool(self, tool: str, color=None, stamp_name: str | None = None) -> None:
        self.tool = tool
        if color is not None:
            self.color = color
        if stamp_name:
            self.stamp_name = stamp_name
        self._reset_gesture()
        self.setCursor(self._cursor_for_tool())
        self.update()

    def _cursor_for_tool(self) -> QCursor:
        if self.tool == "hand":
            return QCursor(Qt.OpenHandCursor)
        if self.tool == "select":
            return QCursor(Qt.IBeamCursor)
        if self.tool == "edittext":
            return QCursor(Qt.PointingHandCursor)
        if self.tool in ("note", "stamp", "textbox", "text", "signature", "image"):
            return QCursor(Qt.PointingHandCursor)
        return QCursor(Qt.CrossCursor)

    def set_page_data(self, text: TextPage | None = None, links: list[LinkInfo] | None = None,
                      revision: int = -1) -> None:
        if text is not None:
            self._text = text
            self._text_revision = revision
        if links is not None:
            self._links = links

    def invalidate_page(self) -> None:
        self._text = None
        self._links = []

    def set_image(self, image: QImage, token: int, zoom: float) -> None:
        if abs(zoom - self.zoom) > 0.0001:
            return
        self.image = image
        self._token = token
        self.update()

    def set_search_rects(
        self,
        rects: list[tuple[float, float, float, float]],
        active: tuple[float, float, float, float] | None = None,
    ) -> None:
        self._search_rects = rects
        self._active_search = active
        self.update()

    def _to_content(self, pos: QPointF) -> QPointF:
        return QPointF(
            pos.x() - PAGE_MARGIN_X,
            pos.y() - PAGE_MARGIN_TOP,
        )

    def _to_page(self, pos: QPointF) -> QPointF:
        c = self._to_content(pos)
        return QPointF(c.x() / self.zoom, c.y() / self.zoom)

    def _page_rect_to_widget(self, r: tuple[float, float, float, float]) -> QRectF:
        x0, y0, x1, y1 = r
        return QRectF(
            PAGE_MARGIN_X + x0 * self.zoom,
            PAGE_MARGIN_TOP + y0 * self.zoom,
            (x1 - x0) * self.zoom,
            (y1 - y0) * self.zoom,
        )

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        pal = palette()
        content = self.content_rect()

        shadow_color = QColor(0, 0, 0, 52 if not pal.is_dark else 120)
        for i, alpha in ((1, shadow_color.alpha() // 2), (0, shadow_color.alpha())):
            shadow = QPainterPath()
            shadow.addRoundedRect(content.adjusted(-1 - i, 3 + i, 1 + i, 6 + i), 2, 2)
            c = QColor(shadow_color)
            c.setAlpha(alpha)
            p.fillPath(shadow, c)

        p.fillRect(content, QColor(pal.page))
        if self.image is not None:
            p.drawImage(content, self.image)
        else:
            p.setPen(QColor(pal.faint))
            font = p.font()
            font.setPointSize(8)
            p.setFont(font)
            p.drawText(content, Qt.AlignCenter, f"Page {self.index + 1}")

        p.save()
        p.setClipRect(content)
        self._paint_search(p)
        self._paint_selection(p)
        if self._redaction_rects:
            p.setPen(QPen(QColor(190, 55, 48), 1.2))
            overlay = QColor(190, 55, 48, 55)
            for r in self._redaction_rects:
                p.fillRect(self._page_rect_to_widget(r), overlay)
                p.drawRect(self._page_rect_to_widget(r))
        if self._shape_rect is not None:
            c = QColor(self.color[0] * 255, self.color[1] * 255, self.color[2] * 255, 50)
            p.fillRect(self._shape_rect, c)
            p.setPen(QPen(QColor(190, 90, 80), 1.2))
            p.drawRect(self._shape_rect)
        if len(self._ink_points) > 1:
            p.setPen(QPen(QColor(180, 60, 50), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(self._ink_points)
        p.restore()

        p.setPen(QPen(QColor(pal.border), 1))
        p.drawRect(content)
        p.end()

    def _paint_search(self, p: QPainter) -> None:
        pal = palette()
        if not self._search_rects:
            return
        base = QColor(pal.search)
        for r in self._search_rects:
            rr = self._page_rect_to_widget(r)
            c = QColor(base)
            c.setAlpha(105)
            p.fillRect(rr, c)
        if self._active_search is not None:
            rr = self._page_rect_to_widget(self._active_search)
            c = QColor(pal.search_active)
            c.setAlpha(165)
            p.fillRect(rr, c)
            p.setPen(QPen(QColor(pal.warning), 1.4))
            p.drawRect(rr.adjusted(-1, -1, 1, 1))

    def _paint_selection(self, p: QPainter) -> None:
        if not self.has_selection:
            return
        pal = palette()
        c = QColor(pal.accent)
        c.setAlpha(58)
        p.setPen(Qt.NoPen)
        for r in self._selection_rects():
            p.fillRect(r, c)

    def _selection_indices(self) -> tuple[int, int] | None:
        if self._sel_anchor is None or self._sel_cursor is None or self._text is None:
            return None
        a, b = sorted((self._sel_anchor, self._sel_cursor))
        a = max(0, min(a, len(self._text.chars) - 1))
        b = max(0, min(b, len(self._text.chars) - 1))
        return (a, b)

    @property
    def has_selection(self) -> bool:
        return self._selection_indices() is not None and bool(self.selected_text)

    def selected_text(self) -> str:
        idx = self._selection_indices()
        if not idx or self._text is None:
            return ""
        a, b = idx
        chars = self._text.chars[a : b + 1]
        out: list[str] = []
        last_line = None
        for ch in chars:
            if last_line is not None and ch.line != last_line:
                out.append("\n")
            out.append(ch.text)
            last_line = ch.line
        return "".join(out).strip("\n")

    def selected_quads(self) -> list[tuple[float, float, float, float]]:
        idx = self._selection_indices()
        if not idx or self._text is None:
            return []
        a, b = idx
        groups: dict[int, list[tuple[float, float, float, float]]] = {}
        for ch in self._text.chars[a : b + 1]:
            if not ch.text.strip():
                continue
            groups.setdefault(ch.line, []).append(ch.bbox)
        quads = []
        for line, boxes in groups.items():
            x0 = min(box[0] for box in boxes)
            y0 = min(box[1] for box in boxes)
            x1 = max(box[2] for box in boxes)
            y1 = max(box[3] for box in boxes)
            quads.append((x0, max(0, y0 - 1), x1, min(self.page_size[1], y1 + 1)))
        return quads

    def _selection_rects(self) -> list[QRectF]:
        idx = self._selection_indices()
        if not idx or self._text is None:
            return []
        a, b = idx
        groups: dict[int, tuple[float, float, float, float]] = {}
        for ch in self._text.chars[a : b + 1]:
            box = ch.bbox
            prev = groups.get(ch.line)
            if prev is None:
                groups[ch.line] = box
            else:
                groups[ch.line] = (
                    min(prev[0], box[0]),
                    min(prev[1], box[1]),
                    max(prev[2], box[2]),
                    max(prev[3], box[3]),
                )
        return [self._page_rect_to_widget(box) for box in groups.values()]

    # ------------------------------------------------------------------ events
    def _ensure_text(self) -> TextPage | None:
        if self._text is None:
            try:
                self._text = self.viewer.session.text_page(self.index)
            except Exception:
                self._text = TextPage(chars=(), width=self.page_size[0], height=self.page_size[1])
        return self._text

    def _char_at(self, page_pos: QPointF) -> int | None:
        text = self._ensure_text()
        if text is None or not text.chars:
            return None
        x, y = page_pos.x(), page_pos.y()
        for i, ch in enumerate(text.chars):
            x0, y0, x1, y1 = ch.bbox
            if x0 - 1 <= x <= x1 + 1 and y0 - 1 <= y <= y1 + 1:
                return i
        return None

    def _nearest_char(self, page_pos: QPointF) -> int | None:
        text = self._ensure_text()
        if text is None or not text.chars:
            return None
        px, py = page_pos.x(), page_pos.y()
        best = None
        best_dist = 1e18
        for i, ch in enumerate(text.chars):
            x0, y0, x1, y1 = ch.bbox
            # Prefer same-line characters when the pointer is beside text.
            dx = max(x0 - px, 0, px - x1)
            dy = max(y0 - py, 0, py - y1)
            dist = dx * dx + dy * dy
            if dist < best_dist:
                best_dist = dist
                best = i
        return best

    def _word_at(self, index: int) -> tuple[int, int]:
        text = self._ensure_text()
        if text is None or not text.chars:
            return (0, 0)
        a = b = index
        line = text.chars[index].line
        while a > 0 and text.chars[a - 1].line == line and not text.chars[a - 1].text.isspace():
            a -= 1
        while (
            b + 1 < len(text.chars)
            and text.chars[b + 1].line == line
            and not text.chars[b + 1].text.isspace()
        ):
            b += 1
        return a, b

    def set_selection(self, a: int | None, b: int | None, emit: bool = True) -> None:
        self._sel_anchor = a
        self._sel_cursor = b
        self.update()
        if emit:
            self.selectionChanged.emit(self.index, self.selected_text(), self.selected_quads())

    def clear_selection(self, emit: bool = True) -> None:
        self.set_selection(None, None, emit)

    def select_all(self) -> None:
        text = self._ensure_text()
        if text and text.chars:
            self.set_selection(0, len(text.chars) - 1, emit=True)

    def _reset_gesture(self) -> None:
        self._dragging = False
        self._drag_start = None
        self._drag_last = None
        self._drag_origin = None
        self._ink_points = []
        self._shape_rect = None
        self._redaction_rects = []
        self._panning = False
        self._pan_start = None
        self.update()

    def _link_at(self, page_pos: QPointF) -> LinkInfo | None:
        for link in self._links:
            x0, y0, x1, y1 = link.rect
            if x0 <= page_pos.x() <= x1 and y0 <= page_pos.y() <= y1:
                return link
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MiddleButton:
            self._pan_start = event.position()
            self._panning = True
            self.setCursor(Qt.ClosedHandCursor)
            return
        if event.button() != Qt.LeftButton:
            return
        self.viewer.setFocus(Qt.MouseFocusReason)
        self.pageFocused.emit(self.index)
        pos = event.position()
        page_pos = self._to_page(pos)
        self._drag_start = pos
        self._drag_last = pos

        if self.tool == "hand":
            self._panning = True
            self._pan_start = pos
            self.setCursor(Qt.ClosedHandCursor)
            return

        if self.tool in ("select", "highlight", "underline", "strikeout", "redact"):
            index = self._char_at(page_pos)
            if index is None:
                index = self._nearest_char(page_pos)
                # Do not start a selection when the click is far away from text.
                if index is not None:
                    ch = self._ensure_text().chars[index]  # type: ignore[union-attr]
                    cx0, cy0, cx1, cy1 = ch.bbox
                    dx = max(cx0 - page_pos.x(), 0, page_pos.x() - cx1)
                    dy = max(cy0 - page_pos.y(), 0, page_pos.y() - cy1)
                    if dx * dx + dy * dy > 400:
                        index = None
            if index is not None:
                self._dragging = True
                self._pending_selection = True
                self.set_selection(index, index)
            else:
                self.clear_selection()
            return

        if self.tool == "ink":
            self._dragging = True
            self._ink_points = [pos]
            return

        if self.tool in ("rect", "textbox", "image"):
            self._dragging = True
            self._drag_origin = pos
            self._shape_rect = QRectF(pos, pos)
            return

        if self.tool == "stamp":
            self.stampRequested.emit(self.index, page_pos.x(), page_pos.y())
            return
        if self.tool == "note":
            self.noteRequested.emit(self.index, page_pos.x(), page_pos.y())
            return
        if self.tool == "edittext":
            self.editTextRequested.emit(self.index, page_pos.x(), page_pos.y())
            return
        if self.tool == "text":
            self.textRequested.emit(self.index, page_pos.x(), page_pos.y())
            return
        if self.tool == "signature":
            self.signatureRequested.emit(self.index, page_pos.x(), page_pos.y())
            return

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        page_pos = self._to_page(pos)
        if self._panning and self._pan_start is not None:
            delta = pos - self._pan_start
            self._pan_start = pos
            self.viewer.scroll_by(-delta.x(), -delta.y())
            return
        if self.tool == "select" and not self._dragging:
            link = self._link_at(page_pos)
            want_hand = link is not None
            if want_hand != self._hover_link:
                self._hover_link = want_hand
                self.setCursor(Qt.PointingHandCursor if want_hand else Qt.IBeamCursor)
            if not want_hand:
                text = self._text
                if text is None and self.viewer.should_load_text_on_hover():
                    text = self._ensure_text()
                if text is not None and self._char_at(page_pos) is not None:
                    self.setCursor(Qt.IBeamCursor)
        if self.tool == "edittext" and not self._dragging:
            # Load the text layer on demand so the I-beam appears over both
            # normal PDF text and invisible OCR text.
            text = self._ensure_text()
            over_text = text is not None and self._char_at(page_pos) is not None
            self.setCursor(Qt.IBeamCursor if over_text else Qt.ArrowCursor)
        if self._dragging:
            index = self._nearest_char(page_pos)
            if index is not None and self.tool in ("select", "highlight", "underline", "strikeout", "redact"):
                self.set_selection(self._sel_anchor, index, emit=True)
            elif self.tool == "ink":
                self._ink_points.append(pos)
                self.update()
            elif self.tool in ("rect", "textbox", "image"):
                origin = self._drag_origin or pos
                self._shape_rect = QRectF(origin, pos).normalized()
                self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MiddleButton:
            self._panning = False
            self.setCursor(self._cursor_for_tool())
            return
        if event.button() != Qt.LeftButton:
            return
        pos = event.position()
        page_pos = self._to_page(pos)
        was_dragging = self._dragging
        moved = self._drag_start is not None and (pos - self._drag_start).manhattanLength() > 3

        if self._panning:
            self._panning = False
            self.setCursor(self._cursor_for_tool())
            self._reset_gesture()
            return

        if self.tool in ("select", "highlight", "underline", "strikeout", "redact"):
            self._dragging = False
            if self.tool == "select":
                if not moved and not self.has_selection:
                    link = self._link_at(page_pos)
                    if link is not None:
                        if link.uri:
                            self.linkActivated.emit(link.uri)
                        elif link.page >= 0:
                            self.internalLink.emit(link.page)
                self._pending_selection = False
                return
            if self.has_selection:
                quads = self.selected_quads()
                if self.tool == "redact":
                    self._redaction_rects = quads
                    self.update()
                    self.redactionRequested.emit(self.index, quads)
                    QTimer.singleShot(250, self._clear_redaction_preview)
                else:
                    self.markupRequested.emit(self.index, quads, self.tool)
                self.clear_selection()
            self._pending_selection = False
            return

        if self.tool == "ink" and was_dragging:
            points = [(self._to_page(p).x(), self._to_page(p).y()) for p in self._ink_points]
            if len(points) > 1:
                self.inkRequested.emit(self.index, points)
            self._reset_gesture()
            return

        if self.tool in ("rect", "textbox", "image") and was_dragging:
            rect = self._shape_rect
            self._reset_gesture()
            if rect is not None and rect.width() > 6 and rect.height() > 6:
                page_rect = (
                    (rect.x() - PAGE_MARGIN_X) / self.zoom,
                    (rect.y() - PAGE_MARGIN_TOP) / self.zoom,
                    (rect.right() - PAGE_MARGIN_X) / self.zoom,
                    (rect.bottom() - PAGE_MARGIN_TOP) / self.zoom,
                )
                if self.tool == "rect":
                    self.rectRequested.emit(self.index, page_rect)
                elif self.tool == "image":
                    self.imageRequested.emit(self.index, page_rect[0], page_rect[1])
                else:
                    self.textboxRequested.emit(self.index, page_rect[0], page_rect[1])
            return

        self._reset_gesture()

    def _clear_redaction_preview(self) -> None:
        self._redaction_rects = []
        self.update()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        if self.tool not in ("select", "highlight", "underline", "strikeout", "redact"):
            return
        page_pos = self._to_page(event.position())
        index = self._char_at(page_pos)
        if index is None:
            return
        a, b = self._word_at(index)
        self.set_selection(a, b, emit=True)
        if self.tool != "select" and self.has_selection:
            quads = self.selected_quads()
            if self.tool == "redact":
                self._redaction_rects = quads
                self.update()
                self.redactionRequested.emit(self.index, quads)
                QTimer.singleShot(250, self._clear_redaction_preview)
            else:
                self.markupRequested.emit(self.index, quads, self.tool)
            self.clear_selection()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.setCursor(self._cursor_for_tool())
        super().leaveEvent(event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if event.modifiers() & Qt.ControlModifier:
            self.zoomRequested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        copy = menu.addAction(icons.icon("copy"), "Copy")
        copy.setEnabled(self.has_selection)
        copy.triggered.connect(self.viewer.copy_selection)
        select_all = menu.addAction("Select all on page")
        select_all.triggered.connect(self.select_all)
        menu.addSeparator()
        highlight = menu.addAction(icons.icon("highlighter"), "Highlight selection")
        highlight.setEnabled(self.has_selection)
        highlight.triggered.connect(lambda: self.viewer.apply_markup_to_selection("highlight"))
        note = menu.addAction(icons.icon("sticky-note"), "Add note here")
        page_pos = self._to_page(event.pos())
        note.triggered.connect(lambda: self.noteRequested.emit(self.index, page_pos.x(), page_pos.y()))
        menu.addSeparator()
        zoom = menu.addAction(icons.icon("search"), "Zoom to 100%")
        zoom.triggered.connect(lambda: self.viewer.set_zoom(1.0))
        rotate_l = menu.addAction(icons.icon("rotate-ccw"), "Rotate page left")
        rotate_l.triggered.connect(lambda: self.viewer.rotate_current_page(-90))
        rotate_r = menu.addAction(icons.icon("rotate-cw"), "Rotate page right")
        rotate_r.triggered.connect(lambda: self.viewer.rotate_current_page(90))
        menu.exec(event.globalPos())


class PageStrip(QWidget):
    def __init__(self, viewer: "DocumentViewer") -> None:
        super().__init__(viewer)
        self.viewer = viewer
        self.setObjectName("CanvasViewport")
        self.setAutoFillBackground(False)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(STRIP_MARGIN_X, STRIP_MARGIN_TOP, STRIP_MARGIN_X, STRIP_MARGIN_BOTTOM)
        self._layout.setSpacing(PAGE_GAP)
        self._layout.addStretch(0)
        self.pages: list[PageWidget] = []
        self.rows: list[QWidget] = []

    def clear_pages(self) -> None:
        self.rows.clear()
        self.pages.clear()
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # Hide the old row immediately; deleteLater() is deferred and
                # a still-visible row can flash over the rebuilt page strip.
                widget.hide()
                widget.deleteLater()

    def add_page(self, page: PageWidget) -> None:
        row = QWidget(self)
        row.setObjectName("PageRow")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addStretch(1)
        h.addWidget(page, 0, Qt.AlignHCenter)
        h.addStretch(1)
        self._layout.addWidget(row, 0, Qt.AlignHCenter)
        self.pages.append(page)
        self.rows.append(row)


class DocumentViewer(QWidget):
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    selectionChanged = Signal(int, str, object)
    toast = Signal(str)
    hintChanged = Signal(str, str)
    noteRequested = Signal(int, float, float)
    textboxRequested = Signal(int, float, float)
    textRequested = Signal(int, float, float)
    editTextRequested = Signal(int, float, float)
    signatureRequested = Signal(int, float, float)
    imageRequested = Signal(int, float, float)
    redactionRequested = Signal(int, object)
    linkActivated = Signal(str)
    annotationCreated = Signal(object)
    toolChanged = Signal(str)

    def __init__(self, session: DocumentSession, render_service: RenderService, parent=None) -> None:
        super().__init__(parent)
        self.session = session
        self.render_service = render_service
        self.tool = "select"
        self.annotation_color = (0.96, 0.75, 0.26)
        self.stamp_name = "Approved"
        self._zoom = 1.0
        self._fit_mode: str | None = "width"
        self._current_page = 0
        self._selection = Selection(0, "", [], [])
        self._doc_revision = session.revision
        self._pending: dict[int, tuple[int, float, int]] = {}
        self._latest_tokens: dict[int, int] = {}
        self._search_matches: list[SearchMatch] = []
        self._active_search = -1
        self._initial_fit_done = False
        self._active = True
        self._layout_mode = "continuous"
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.setInterval(45)
        self._scroll_timer.timeout.connect(self._on_scroll_settled)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.scroll.viewport().setObjectName("CanvasViewport")
        self.scroll.viewport().installEventFilter(self)
        self.strip = PageStrip(self)
        self.scroll.setWidget(self.strip)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.scroll)

        self.scroll.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self.scroll.horizontalScrollBar().valueChanged.connect(self._on_scrolled)
        self.render_service.rendered.connect(self._on_rendered)
        self.render_service.failed.connect(self._on_render_failed)
        self.setFocusPolicy(Qt.StrongFocus)
        self._build_pages()
        if session.page_count:
            self._apply_search_rects()

    # ------------------------------------------------------------------ document
    def set_render_revision(self, revision: int) -> None:
        self._doc_revision = revision
        self._pending.clear()

    def _build_pages(self) -> None:
        self.strip.clear_pages()
        for i, size in enumerate(self.session.page_sizes):
            page = PageWidget(i, size, self)
            page.set_zoom(self._zoom)
            page.needsRender.connect(self._request_page)
            page.pageFocused.connect(self._on_page_focused)
            page.selectionChanged.connect(self._on_selection_changed)
            page.markupRequested.connect(self._on_markup_requested)
            page.inkRequested.connect(self._on_ink_requested)
            page.rectRequested.connect(self._on_rect_requested)
            page.stampRequested.connect(self._on_stamp_requested)
            page.noteRequested.connect(self.noteRequested)
            page.textboxRequested.connect(self.textboxRequested)
            page.textRequested.connect(self.textRequested)
            page.editTextRequested.connect(self.editTextRequested)
            page.signatureRequested.connect(self.signatureRequested)
            page.imageRequested.connect(self._on_image_requested)
            page.redactionRequested.connect(self.redactionRequested)
            page.linkActivated.connect(self.linkActivated)
            page.internalLink.connect(self.goto_page)
            page.zoomRequested.connect(lambda d: self.zoom_by(1.15 if d > 0 else 1 / 1.15))
            page.set_tool(self.tool, self.annotation_color, self.stamp_name)
            self.strip.add_page(page)
        self.strip.adjustSize()
        self.strip.updateGeometry()
        if self._search_matches:
            self._apply_search_rects()
        self._apply_layout_mode()

    def on_document_changed(self, structural: bool) -> None:
        self.set_render_revision(self.session.revision)
        self.clear_selection()
        if structural:
            old_page = min(self._current_page, max(0, self.session.page_count - 1))
            self._build_pages()
            if self._fit_mode:
                self._apply_fit(silent=True)
            QTimer.singleShot(0, lambda: self.goto_page(old_page, quiet=True))
        else:
            for page in self.strip.pages:
                page.invalidate_page()
            self._refresh_visible(force=True)
        self._apply_search_rects()

    def _request_page(self, index: int) -> None:
        if not (0 <= index < len(self.strip.pages)):
            return
        key = (self._doc_revision, round(self._zoom, 5))
        pending = self._pending.get(index)
        if pending and (pending[1], pending[2]) == key:
            return
        token = self.render_service.request(
            index,
            self._zoom,
            self.devicePixelRatioF() or 1.0,
            kind="page",
            annots=True,
        )
        self._pending[index] = (token, round(self._zoom, 5), self._doc_revision)
        self._latest_tokens[index] = token

    def _on_rendered(self, result: RenderResult) -> None:
        if result.kind != "page":
            return
        if result.revision != self._doc_revision:
            return
        if not (0 <= result.page < len(self.strip.pages)):
            return
        if self._latest_tokens.get(result.page) != result.token:
            return
        pending = self._pending.get(result.page)
        if pending is not None and pending[0] == result.token:
            self._pending.pop(result.page, None)
        page = self.strip.pages[result.page]
        if abs(result.zoom - self._zoom) < 0.0001:
            page.set_image(result.image, result.token, result.zoom)

    def _on_render_failed(self, token: int, message: str) -> None:
        for page, pending in list(self._pending.items()):
            if pending[0] == token:
                self._pending.pop(page, None)
        if token >= 0:
            self.toast.emit(message)

    # --------------------------------------------------------------------- view
    @property
    def zoom(self) -> float:
        return self._zoom

    def _set_zoom_internal(self, zoom: float, anchor: tuple[int, float] | None = None) -> None:
        zoom = max(0.2, min(4.0, zoom))
        if abs(zoom - self._zoom) < 0.0001:
            return
        if anchor is None:
            anchor = self._viewport_anchor()
        self._zoom = zoom
        for page in self.strip.pages:
            page._pending_selection = False
            page.set_zoom(zoom)
        self._pending.clear()
        self.strip.layout().invalidate()
        self.strip.adjustSize()
        self.strip.updateGeometry()
        self._apply_search_rects()
        self.zoomChanged.emit(zoom)
        QTimer.singleShot(0, lambda: self._restore_anchor(anchor))
        QTimer.singleShot(10, self._refresh_visible)

    def set_zoom(self, zoom: float) -> None:
        self._fit_mode = None
        self._set_zoom_internal(zoom)

    def zoom_by(self, factor: float) -> None:
        self._fit_mode = None
        self._set_zoom_internal(self._zoom * factor)
        self._refresh_visible(force=True)

    def zoom_in(self) -> None:
        self._fit_mode = None
        nxt = next((z for z in ZOOM_STEPS if z > self._zoom + 0.001), 4.0)
        self._set_zoom_internal(nxt)

    def zoom_out(self) -> None:
        self._fit_mode = None
        prev = next((z for z in reversed(ZOOM_STEPS) if z < self._zoom - 0.001), 0.2)
        self._set_zoom_internal(prev)

    def fit_width(self) -> None:
        self._fit_mode = "width"
        self._apply_fit()

    def fit_page(self) -> None:
        self._fit_mode = "page"
        self._apply_fit()

    def actual_size(self) -> None:
        self._fit_mode = None
        self._set_zoom_internal(1.0)

    def fit_mode(self) -> str | None:
        return self._fit_mode

    # ------------------------------------------------------------------- layout
    @property
    def layout_mode(self) -> str:
        return self._layout_mode

    def set_layout_mode(self, mode: str) -> None:
        mode = "single" if mode == "single" else "continuous"
        if mode == self._layout_mode:
            return
        self._layout_mode = mode
        self._apply_layout_mode()
        if mode == "single":
            self.goto_page(self._current_page, quiet=True)

    def _apply_layout_mode(self) -> None:
        if not self.strip.rows:
            return
        current = max(0, min(self._current_page, len(self.strip.rows) - 1))
        self._current_page = current
        single = self._layout_mode == "single"
        for i, row in enumerate(self.strip.rows):
            row.setVisible(not single or i == current)
        self.strip.layout().invalidate()
        self.strip.adjustSize()
        self.strip.updateGeometry()
        if single:
            self.scroll.verticalScrollBar().setValue(0)

    def _apply_fit(self, silent: bool = False) -> None:
        if not self._active:
            return
        try:
            page_count = self.session.page_count
        except Exception:
            # A queued fit/resize timer can fire after a workspace is closed.
            return
        if not page_count:
            return
        if self._fit_mode == "width":
            max_w = max(w for w, _ in self.session.page_sizes)
            avail = self.scroll.viewport().width() - (STRIP_MARGIN_X * 2 + PAGE_MARGIN_X * 2 + 16)
            zoom = avail / max(max_w, 1)
        else:
            page = self._current_page if self._current_page < self.session.page_count else 0
            h = self.session.page_size(page)[1]
            avail = self.scroll.viewport().height() - (STRIP_MARGIN_TOP + STRIP_MARGIN_BOTTOM + PAGE_MARGIN_TOP + PAGE_MARGIN_BOTTOM + 12)
            zoom = avail / max(h, 1)
        self._set_zoom_internal(zoom)
        if not silent:
            self._refresh_visible(force=True)

    def _viewport_anchor(self) -> tuple[int, float]:
        if not self.strip.pages:
            return (0, 0.0)
        vp_top = self.scroll.verticalScrollBar().value()
        center = vp_top + self.scroll.viewport().height() / 2
        best_page = 0
        best_ratio = 0.0
        for page in self.strip.pages:
            top = page.mapTo(self.strip, QPoint(0, 0)).y()
            h = max(page.height(), 1)
            if top <= center <= top + h or top <= center < top + h + PAGE_GAP:
                best_page = page.index
                best_ratio = max(0.0, min(1.0, (center - top) / h))
                break
            if top < center:
                best_page = page.index
                best_ratio = max(0.0, min(1.0, (center - top) / h))
        return (best_page, best_ratio)

    def _restore_anchor(self, anchor: tuple[int, float]) -> None:
        page_no, ratio = anchor
        if not (0 <= page_no < len(self.strip.pages)):
            return
        page = self.strip.pages[page_no]
        top = page.mapTo(self.strip, QPoint(0, 0)).y()
        target = top + ratio * page.height() - self.scroll.viewport().height() / 2
        self.scroll.verticalScrollBar().setValue(int(max(0, target)))
        self._refresh_visible(force=True)
        self._on_scroll_settled()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self._active:
            return
        if not self._initial_fit_done:
            self._initial_fit_done = True
            QTimer.singleShot(0, self._initial_fit)
        elif self._fit_mode:
            QTimer.singleShot(60, lambda: self._apply_fit(silent=True))
        else:
            QTimer.singleShot(60, self._refresh_visible)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._active:
            return
        if not self._initial_fit_done:
            self._initial_fit_done = True
            QTimer.singleShot(0, self._initial_fit)

    def _initial_fit(self) -> None:
        if not self._active:
            return
        default = self.viewer_setting_fit()
        if default:
            self._fit_mode = default
            self._apply_fit()
        self._refresh_visible(force=True)
        self._on_scroll_settled()

    def viewer_setting_fit(self) -> str:
        try:
            from pdf_studio.storage.settings import Settings

            mode = Settings().get("reading/fit_mode", "width")
            return mode if mode in ("width", "page") else "width"
        except Exception:
            return "width"

    def _on_scrolled(self, _value: int) -> None:
        self._scroll_timer.start()

    def _on_scroll_settled(self) -> None:
        self._refresh_visible()
        if not self.strip.pages:
            return
        vp_top = self.scroll.verticalScrollBar().value()
        center = vp_top + min(140, self.scroll.viewport().height() // 3)
        current = self._current_page
        for page in self.strip.pages:
            top = page.mapTo(self.strip, QPoint(0, 0)).y()
            bottom = top + page.height()
            if top <= center < bottom:
                current = page.index
                break
        if current != self._current_page:
            self._current_page = current
            self.pageChanged.emit(current)

    def scroll_by(self, dx: float, dy: float) -> None:
        self.scroll.horizontalScrollBar().setValue(int(self.scroll.horizontalScrollBar().value() + dx))
        self.scroll.verticalScrollBar().setValue(int(self.scroll.verticalScrollBar().value() + dy))
        self._scroll_timer.start()

    def _visible_pages(self, preload: int = 1) -> list[int]:
        if not self.strip.pages:
            return []
        vp_top = self.scroll.verticalScrollBar().value()
        vp_h = self.scroll.viewport().height()
        visible = []
        for page in self.strip.pages:
            top = page.mapTo(self.strip, QPoint(0, 0)).y()
            bottom = top + page.height()
            if bottom >= vp_top - preload * 260 and top <= vp_top + vp_h + preload * 260:
                visible.append(page.index)
        return visible

    def _refresh_visible(self, force: bool = False) -> None:
        if not self._active:
            return
        if force:
            self._pending.clear()
        for page in self._visible_pages():
            self._request_page(page)

    def shutdown(self) -> None:
        """Stop timers and detach from the render service before the session closes."""
        if not self._active:
            return
        self._active = False
        self._scroll_timer.stop()
        for signal, slot in (
            (self.render_service.rendered, self._on_rendered),
            (self.render_service.failed, self._on_render_failed),
        ):
            try:
                signal.disconnect(slot)
            except (RuntimeError, TypeError):
                pass

    # -------------------------------------------------------------------- nav
    @property
    def current_page(self) -> int:
        return self._current_page

    def set_current_page(self, page: int) -> None:
        self._current_page = max(0, min(page, self.session.page_count - 1))
        self.pageChanged.emit(self._current_page)

    def _on_page_focused(self, page: int) -> None:
        if page != self._current_page:
            self._current_page = page
            self.pageChanged.emit(page)

    def goto_page(self, page: int, quiet: bool = False) -> None:
        if not (0 <= page < len(self.strip.pages)):
            return
        widget = self.strip.pages[page]
        self._current_page = page
        if self._layout_mode == "single":
            self._apply_layout_mode()
        top = widget.mapTo(self.strip, QPoint(0, 0)).y()
        self.scroll.verticalScrollBar().setValue(int(max(0, top - STRIP_MARGIN_TOP)))
        if not quiet:
            self.pageChanged.emit(page)
        self._refresh_visible(force=True)

    def next_page(self) -> None:
        self.goto_page(min(self.session.page_count - 1, self._current_page + 1))

    def prev_page(self) -> None:
        self.goto_page(max(0, self._current_page - 1))

    def first_page(self) -> None:
        self.goto_page(0)

    def last_page(self) -> None:
        self.goto_page(self.session.page_count - 1)

    def current_page_widget(self) -> PageWidget | None:
        if 0 <= self._current_page < len(self.strip.pages):
            return self.strip.pages[self._current_page]
        return None

    # ---------------------------------------------------------------- tools
    def set_tool(self, tool: str, color=None, stamp_name: str | None = None) -> None:
        self.tool = tool
        if color is not None:
            self.annotation_color = color
        if stamp_name:
            self.stamp_name = stamp_name
        for page in self.strip.pages:
            page.set_tool(tool, self.annotation_color, self.stamp_name)
        title, hint = TOOL_HINTS.get(tool, ("", ""))
        self.hintChanged.emit(title, hint)
        self.toolChanged.emit(tool)

    def set_annotation_color(self, color: tuple[float, float, float]) -> None:
        self.annotation_color = color

    def set_stamp(self, name: str) -> None:
        self.stamp_name = name

    # ----------------------------------------------------------- selection/copy
    def _on_selection_changed(self, page: int, text: str, quads) -> None:
        widget = self.strip.pages[page] if 0 <= page < len(self.strip.pages) else None
        rects = widget._selection_rects() if widget else []
        self._selection = Selection(page, text, list(quads), rects)
        self.selectionChanged.emit(page, text, list(quads))

    def clear_selection(self) -> None:
        for page in self.strip.pages:
            if page.has_selection:
                page.clear_selection(emit=False)
        self._selection = Selection(self._current_page, "", [], [])
        self.selectionChanged.emit(self._current_page, "", [])

    @property
    def selection_text(self) -> str:
        return self._selection.text

    @property
    def selection_quads(self) -> list[tuple[float, float, float, float]]:
        return list(self._selection.quads)

    def copy_selection(self) -> None:
        text = self._selection.text
        if not text:
            self.toast.emit("Select some text first.")
            return
        QApplication.clipboard().setText(text)
        self.toast.emit("Copied selection to the clipboard.")

    def select_all_on_page(self) -> None:
        page = self.current_page_widget()
        if page:
            page.select_all()

    def apply_markup_to_selection(self, kind: str) -> None:
        if not self._selection.text or not self._selection.quads:
            self.toast.emit("Select some text first.")
            return
        self._add_markup(self._selection.page, self._selection.quads, kind)

    def _on_markup_requested(self, page: int, quads, kind: str) -> None:
        self._add_markup(page, quads, kind)

    def _add_markup(self, page: int, quads, kind: str) -> None:
        try:
            info = self.session.add_markup(
                page, quads, kind, color=self.annotation_color, author="You"
            )
            self.annotationCreated.emit(info)
            self.toast.emit(f"{kind.capitalize()} added.")
        except Exception as exc:
            self.toast.emit(str(exc))

    def _on_ink_requested(self, page: int, points) -> None:
        try:
            info = self.session.add_ink(page, [points], color=self.annotation_color)
            self.annotationCreated.emit(info)
            self.toast.emit("Ink annotation added.")
        except Exception as exc:
            self.toast.emit(str(exc))

    def _on_rect_requested(self, page: int, rect) -> None:
        try:
            info = self.session.add_rect(page, rect, color=self.annotation_color)
            self.annotationCreated.emit(info)
            self.toast.emit("Rectangle annotation added.")
        except Exception as exc:
            self.toast.emit(str(exc))

    def _on_stamp_requested(self, page: int, x: float, y: float) -> None:
        try:
            rect = (x, y, x + 150, y + 52)
            info = self.session.add_stamp(page, rect, self.stamp_name)
            self.annotationCreated.emit(info)
            self.toast.emit(f"'{self.stamp_name}' stamp added.")
        except Exception as exc:
            self.toast.emit(str(exc))

    def _on_image_requested(self, page: int, x: float, y: float) -> None:
        self.imageRequested.emit(page, x, y)

    # ------------------------------------------------------------------ search
    def set_search_matches(self, matches: list[SearchMatch]) -> None:
        self._search_matches = list(matches)
        self._active_search = -1
        self._apply_search_rects()

    def _apply_search_rects(self) -> None:
        grouped: dict[int, list[tuple[float, float, float, float]]] = {}
        active_by_page: dict[int, tuple[float, float, float, float]] = {}
        if 0 <= self._active_search < len(self._search_matches):
            m = self._search_matches[self._active_search]
            for r in m.rects:
                active_by_page[m.page] = r
        for m in self._search_matches:
            grouped.setdefault(m.page, []).extend(m.rects)
        for page in self.strip.pages:
            page.set_search_rects(grouped.get(page.index, []), active_by_page.get(page.index))

    def goto_search_result(self, index: int, jump: bool = True) -> None:
        if not (0 <= index < len(self._search_matches)):
            return
        self._active_search = index
        match = self._search_matches[index]
        if jump:
            self.goto_page(match.page)
        self._apply_search_rects()
        page = self.strip.pages[match.page] if match.page < len(self.strip.pages) else None
        if page is not None:
            y = page.mapTo(self.strip, QPoint(0, 0)).y()
            rect = match.rects[0]
            target = y + rect[1] * self._zoom - self.scroll.viewport().height() / 3
            self.scroll.verticalScrollBar().setValue(int(max(0, target)))

    def clear_search(self) -> None:
        self._search_matches = []
        self._active_search = -1
        self._apply_search_rects()

    @property
    def search_match_count(self) -> int:
        return len(self._search_matches)

    # ------------------------------------------------------------------ helpers
    def rotate_current_page(self, delta: int) -> None:
        try:
            self.session.rotate_pages([self._current_page], delta)
        except Exception as exc:
            self.toast.emit(str(exc))

    def should_load_text_on_hover(self) -> bool:
        return False

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.scroll.viewport() and event.type() == QEvent.Wheel:
            if event.modifiers() & Qt.ControlModifier:
                before = self._viewport_anchor()
                factor = 1.12 if event.angleDelta().y() > 0 else 1 / 1.12
                self._fit_mode = None
                self._set_zoom_internal(self._zoom * factor, anchor=before)
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Escape:
            self.clear_selection()
            if self.tool != "select":
                self.set_tool("select")
        elif event.matches(QKeySequence.StandardKey.Copy):
            self.copy_selection()
        elif event.matches(QKeySequence.StandardKey.SelectAll):
            self.select_all_on_page()
        elif event.key() == Qt.Key_H and not event.modifiers():
            self.set_tool("highlight")
        elif event.key() == Qt.Key_U and not event.modifiers():
            self.set_tool("underline")
        elif event.key() == Qt.Key_N and not event.modifiers():
            self.set_tool("note")
        elif event.key() == Qt.Key_V and not event.modifiers():
            self.set_tool("select")
        else:
            super().keyPressEvent(event)
