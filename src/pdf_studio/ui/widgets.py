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

"""Small reusable UI primitives used across the shell."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdf_studio import icons
from pdf_studio.theme import palette


def icon_button(
    name: str,
    tooltip: str,
    *,
    checkable: bool = False,
    size: int = 18,
    button_size: int | None = None,
    object_name: str = "IconButton",
) -> QToolButton:
    btn = QToolButton()
    btn.setIcon(icons.icon(name))
    btn.setIconSize(QSize(size, size))
    btn.setToolTip(tooltip)
    btn.setAccessibleName(tooltip)
    btn.setCheckable(checkable)
    btn.setAutoRaise(True)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setObjectName(object_name)
    if button_size:
        btn.setFixedSize(button_size, button_size)
    return btn


def toolbar_button(
    name: str,
    text: str,
    tooltip: str | None = None,
    *,
    checkable: bool = False,
    label: bool = True,
    color: str | None = None,
) -> QToolButton:
    btn = QToolButton()
    btn.setIcon(icons.icon(name, color=color))
    btn.setIconSize(QSize(18, 18))
    if label:
        btn.setText(text)
        btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    btn.setToolTip(tooltip or text)
    btn.setAccessibleName(text or tooltip or name.replace("-", " ").title())
    btn.setCheckable(checkable)
    btn.setAutoRaise(True)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setObjectName("ToolbarButton")
    return btn


def mode_button(name: str, text: str) -> QToolButton:
    btn = QToolButton()
    btn.setIcon(icons.icon(name))
    btn.setIconSize(QSize(17, 17))
    btn.setText(text)
    btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    btn.setCheckable(True)
    btn.setAutoRaise(True)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setObjectName("ModeButton")
    btn.setAccessibleName(f"{text} workspace")
    return btn


def rail_button(name: str, tooltip: str) -> QToolButton:
    btn = icon_button(name, tooltip, checkable=True, size=18, button_size=40, object_name="RailButton")
    return btn


class VDivider(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("VDivider")
        self.setFixedWidth(1)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)


class HDivider(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Divider")
        self.setFixedHeight(1)


class EllipsisLabel(QLabel):
    def __init__(self, text: str = "", parent=None, *, elide_mode=Qt.ElideMiddle) -> None:
        super().__init__(text, parent)
        self._full_text = text
        self._elide_mode = elide_mode
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setTextInteractionFlags(Qt.NoTextInteraction)

    def setText(self, text: str) -> None:  # noqa: N802 (Qt naming)
        self._full_text = text
        self.setToolTip(text)
        self._update_elide()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_elide()

    def _update_elide(self) -> None:
        metrics = self.fontMetrics()
        elided = metrics.elidedText(self._full_text, self._elide_mode, max(20, self.width() - 2))
        super().setText(elided)

    def full_text(self) -> str:
        return self._full_text


class SectionLabel(QLabel):
    def __init__(self, text: str, parent=None) -> None:
        super().__init__(text.upper(), parent)
        self.setObjectName("SmallCaps")


class Badge(QLabel):
    def __init__(self, text: str = "", accent: bool = False, parent=None) -> None:
        super().__init__(text, parent)
        self.setObjectName("AccentBadge" if accent else "Badge")
        self.setAlignment(Qt.AlignCenter)


class SearchField(QLineEdit):
    def __init__(self, placeholder: str = "Search in document", parent=None) -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setObjectName("SearchInput")
        self.addAction(icons.icon("search", palette().faint), QLineEdit.LeadingPosition)
        self.setMinimumHeight(30)
        self.setAccessibleName(placeholder)


class Toast(QFrame):
    """Non-blocking feedback anchored to the bottom of a parent widget."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("ToastHost")
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        # A child widget cannot animate windowOpacity, so the whole host fades
        # through one opacity effect. Keeping a second drop-shadow effect on the
        # card suppresses painting on some Qt backends (the toast appears blank),
        # so the card uses a flat background and the host owns the only effect.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self._card = QFrame(self)
        self._card.setObjectName("Toast")
        layout = QHBoxLayout(self._card)
        layout.setContentsMargins(16, 9, 16, 9)
        self._label = QLabel("", self._card)
        self._label.setWordWrap(False)
        layout.addWidget(self._label)
        outer.addWidget(self._card)
        self._fade = QGraphicsOpacityEffect(self)
        self._fade.setOpacity(1.0)
        self.setGraphicsEffect(self._fade)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._anim = QPropertyAnimation(self._fade, b"opacity", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.finished.connect(self._after_fade)
        self.hide()

    def show_message(self, text: str, duration: int = 3200) -> None:
        self._label.setText(text)
        self._card.adjustSize()
        self._place()
        self._anim.stop()
        self._fade.setOpacity(1.0)
        self.show()
        self.raise_()
        self._timer.start(duration)

    def _place(self) -> None:
        parent = self.parentWidget()
        if not parent:
            return
        width = min(self._card.sizeHint().width(), max(280, parent.width() - 80))
        self.setFixedWidth(width)
        self.adjustSize()
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - 22
        self.move(max(12, x), max(12, y))

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._fade.opacity())
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _after_fade(self) -> None:
        if self._fade.opacity() <= 0.01:
            self.hide()
            self._fade.setOpacity(1.0)


class ToolTile(QFrame):
    clicked = Signal()

    def __init__(self, icon_name: str, title: str, description: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ToolTile")
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setMinimumHeight(84)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(0)

        # Icon and bold title share one line; the description spans the full
        # card width underneath, so the whole tool reads in two or three lines.
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        self._icon = QLabel(self)
        self._icon.setObjectName("ToolIcon")
        self._icon.setPixmap(icons.pixmap(icon_name, 16, palette().accent))
        self._icon.setFixedSize(26, 26)
        self._icon.setAlignment(Qt.AlignCenter)
        top.addWidget(self._icon)

        self._title = QLabel(title, self)
        self._title.setObjectName("ToolTileTitle")
        self._title.setWordWrap(True)
        self._title.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        top.addWidget(self._title, 1)
        layout.addLayout(top)
        layout.addSpacing(4)

        # Plain wrapped label rather than an elided one: the full description
        # must always be readable, never clipped with an ellipsis.
        self._desc = QLabel(description, self)
        self._desc.setObjectName("ToolTileDesc")
        self._desc.setWordWrap(True)
        self._desc.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._desc.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.MinimumExpanding)
        layout.addWidget(self._desc, 1)
        # No hover tooltip here: the description is already visible on the card,
        # and the popup felt like a distracting animation on the home grid.
        # Keep the text available to assistive tools without a popup.
        self.setAccessibleName(title)
        self.setAccessibleDescription(description)

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        return QSize(max(150, hint.width()), max(84, hint.height()))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class RecentRow(QFrame):
    openRequested = Signal(str)
    removeRequested = Signal(str)
    pinRequested = Signal(str)

    ROW_HEIGHT = 56

    def __init__(
        self,
        path: str,
        name: str,
        subtitle: str,
        *,
        pinned: bool = False,
        pages: int = 0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.setObjectName("RecentRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(self.ROW_HEIGHT)
        # Keep the recent list calm: no hover popup and no hover repaint.
        layout = QHBoxLayout(self)
        layout.setContentsMargins(9, 6, 6, 6)
        layout.setSpacing(8)

        icon_label = QLabel(self)
        icon_label.setPixmap(icons.pixmap("file-pdf", 22, palette().muted))
        icon_label.setFixedWidth(24)
        icon_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_label)

        text_col = QVBoxLayout()
        text_col.setSpacing(0)
        self._name = EllipsisLabel(name, self)
        self._name.setStyleSheet("font-weight: 500; font-size: 13px;")
        self._sub = EllipsisLabel(subtitle, self)
        self._sub.setObjectName("Muted")
        self._sub.setStyleSheet("font-size: 11px;")
        text_col.addWidget(self._name)
        text_col.addWidget(self._sub)
        layout.addLayout(text_col, 1)

        if pages:
            label = f"{pages} page" if pages == 1 else f"{pages} pages"
            badge = Badge(label, parent=self)
            layout.addWidget(badge)

        pin = icon_button("bookmark", "Unpin" if pinned else "Pin", size=14, button_size=24)
        pin.setIcon(icons.icon("bookmark", palette().accent if pinned else palette().faint))
        pin.clicked.connect(lambda: self.pinRequested.emit(self.path))
        layout.addWidget(pin)

        remove = icon_button("x", "Remove from recent", size=14, button_size=24)
        remove.clicked.connect(lambda: self.removeRequested.emit(self.path))
        layout.addWidget(remove)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.openRequested.emit(self.path)
        super().mouseReleaseEvent(event)


class RecentCard(QFrame):
    openRequested = Signal(str)
    removeRequested = Signal(str)
    pinRequested = Signal(str)

    def __init__(
        self,
        path: str,
        name: str,
        subtitle: str,
        *,
        pinned: bool = False,
        pages: int = 0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.setObjectName("RecentCard")
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        # Enterprise card: fixed but spacious size with nice radius
        self.setFixedSize(200, 100)
        self.setCursor(Qt.PointingHandCursor)

        # --- Visual card ---
        # Card background with subtle elevation
        self.setStyleSheet(
            """
            QFrame#RecentCard {
                background: {p.chrome};
                border: 1px solid {p.border};
                border-radius: 10px;
            }
            QFrame#RecentCard:hover {
                border-color: {p.accent};
                background: {p.hover};
            }
            QFrame#RecentCard:selected {
                border-color: {p.accent};
                background: {p.selection};
            }
        """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)

        # --- Header: icon + pin badge ---
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 2)
        header.setSpacing(8)

        # File type icon (PDF icon)
        self._icon = QLabel(self)
        self._icon.setPixmap(icons.pixmap("file-pdf", 28, palette().muted))
        self._icon.setFixedSize(32, 32)
        self._icon.setAlignment(Qt.AlignCenter)
        header.addWidget(self._icon)

        # Pin badge (show if pinned)
        if pinned:
            pin_badge = QLabel("📌", self)
            pin_badge.setObjectName("PinBadge")
            pin_badge.setStyleSheet("color: #2ecc71; font-size: 16px; font-weight: bold;")
            pin_badge.setAlignment(Qt.AlignCenter)
            header.addWidget(pin_badge)
        header.addStretch(1)

        layout.addLayout(header)

        # --- Document name ---
        self._name = EllipsisLabel(name, self)
        self._name.setStyleSheet(
            "font-weight: 600; font-size: 14px; color: {p.text}; line-height: 1.3;"
        )
        self._name.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self._name)

        # --- Details: pages + modified date ---
        details = QHBoxLayout()
        details.setContentsMargins(0, 2, 0, 0)
        details.setSpacing(12)

        # Pages badge
        if pages:
            pages_text = f"{pages} page" if pages == 1 else f"{pages} pages"
            pages_badge = Badge(pages_text, self)
            pages_badge.setStyleSheet(
                "background: {p.muted}; color: {p.text}; font-size: 10px; padding: 2px 6px; border-radius: 4px;"
            )
            details.addWidget(pages_badge)
        else:
            details.addStretch(1)

        # Modified date (from subtitle/when)
        self._date = EllipsisLabel(subtitle, self)
        self._date.setObjectName("Muted")
        self._date.setStyleSheet(
            "font-size: 10px; color: {p.muted;}"
        )
        details.addWidget(self._date)

        layout.addLayout(details)


# Mouse click handling - emit openRequested on left-click
# (Pin/remove actions are available via context menu or toolbar)
    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.openRequested.emit(self.path)
        super().mouseReleaseEvent(event)


class Spinner(QWidget):
    """A tiny painted busy indicator for the status bar."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(16, 16)
        self.hide()

    def _tick(self) -> None:
        self._angle = (self._angle + 24) % 360
        self.update()

    def start(self) -> None:
        self._timer.start(45)
        self.show()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.translate(self.width() / 2, self.height() / 2)
        p.rotate(self._angle)
        pen = p.pen()
        pen.setWidthF(2.0)
        pen.setCapStyle(Qt.RoundCap)
        pen.setColor(QColor(palette().accent))
        p.setPen(pen)
        rect = self.rect().adjusted(2, 2, -2, -2)
        paintrect = rect.translated(-self.width() / 2, -self.height() / 2)
        p.drawArc(paintrect, 30 * 16, 250 * 16)
        p.end()


def icon_label(name: str, color: str | None = None, size: int = 16) -> QLabel:
    label = QLabel()
    label.setPixmap(icons.pixmap(name, size, color or palette().muted))
    label.setFixedSize(size, size)
    label.setAlignment(Qt.AlignCenter)
    return label


def apply_card_shadow(widget: QWidget, blur: int = 26, alpha: int = 34) -> None:
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setOffset(0, 4)
    effect.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(effect)


class RecentListItem(QFrame):
    """Compact list item for recent documents 4-column grid view."""
    openRequested = Signal(str)
    removeRequested = Signal(str)
    pinRequested = Signal(str)

    def __init__(
        self,
        path: str,
        name: str,
        subtitle: str,
        *,
        pinned: bool = False,
        pages: int = 0,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        # Compact list item size
        self.setFixedSize(128, 56)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("RecentListItem")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        # File icon
        icon = QLabel(self)
        icon.setPixmap(icons.pixmap("file-pdf", 20, palette().muted))
        icon.setFixedSize(20, 20)
        icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon)

        # Text column: name + date
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        self._name = QLabel(name, self)
        self._name.setStyleSheet(
            "font-weight: 500; font-size: 11px; color: %s;" % palette().text
        )
        self._name.setToolTip(name)
        text_col.addWidget(self._name)

        # Subtitle (parent + date)
        self._sub = QLabel(subtitle, self)
        self._sub.setObjectName("Muted")
        self._sub.setStyleSheet("font-size: 9px; color: %s;" % palette().muted)
        text_col.addWidget(self._sub)

        layout.addLayout(text_col, 1)

        # Badge: pages + pin
        badges = QHBoxLayout()
        badges.setContentsMargins(0, 0, 0, 0)
        badges.setSpacing(4)

        if pages:
            p_text = f"{pages} p" if pages == 1 else f"{pages} p"
            p_badge = QLabel(p_text, self)
            p_badge.setStyleSheet(
                "background: %s; color: %s; font-size: 8px; "
                "padding: 1px 4px; border-radius: 3px;" %
                (palette().muted, palette().text)
            )
            badges.addWidget(p_badge)

        if pinned:
            pin_label = QLabel("📌", self)
            pin_label.setStyleSheet("color: #2ecc71; font-size: 10px;")
            badges.addWidget(pin_label)

        badges.addStretch(1)
        layout.addLayout(badges)

        # Mouse click handling
        self._is_action = False

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.openRequested.emit(self.path)
        super().mouseReleaseEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        self.setStyleSheet(
            """
            QFrame#RecentListItem {
                background: %s;
                border-radius: 6px;
            }
            """ % palette().hover
        )
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.setStyleSheet("")
        super().leaveEvent(event)
