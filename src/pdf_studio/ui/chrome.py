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

"""Application chrome: header, workspace navigation, contextual toolbar, status bar."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdf_studio import APP_CREDIT, APP_NAME, icons
from pdf_studio.theme import palette
from pdf_studio.ui.widgets import EllipsisLabel, Spinner, icon_button, mode_button, toolbar_button

MODES = [
    ("home", "house", "Home"),
    ("read", "book-open", "Read"),
    ("comment", "message-square", "Comment"),
    ("edit", "type", "Edit"),
    ("organize", "grid-2x2", "Organize"),
    ("convert", "file-output", "Convert"),
    ("fill", "signature", "Fill & Sign"),
    ("protect", "shield", "Protect"),
]


class HeaderBar(QFrame):
    searchRequested = Signal()
    themeRequested = Signal()
    menuRequested = Signal()
    settingsRequested = Signal()
    minimizeRequested = Signal()
    maximizeRequested = Signal()
    closeRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("HeaderBar")
        self.setFixedHeight(54)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 0, 12, 0)
        layout.setSpacing(9)

        logo = QLabel(self)
        logo.setPixmap(icons.logo_pixmap(27))
        logo.setFixedSize(30, 30)
        logo.setAlignment(Qt.AlignCenter)
        layout.addWidget(logo)
        self._logo = logo
        brand = QLabel(APP_NAME, self)
        brand.setObjectName("BrandName")
        layout.addWidget(brand)
        layout.addSpacing(13)
        sep = QFrame(self)
        sep.setFixedSize(1, 22)
        sep.setStyleSheet(f"background: {palette().border};")
        layout.addWidget(sep)
        self._sep = sep
        layout.addSpacing(11)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        title_col.setContentsMargins(0, 0, 0, 0)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self._title = EllipsisLabel("Home", self)
        self._title.setObjectName("DocTitle")
        self._title.setMinimumWidth(120)
        title_row.addWidget(self._title)
        self._dot = QLabel(self)
        self._dot.setFixedSize(7, 7)
        self._dot.setStyleSheet(f"background: {palette().search_active}; border-radius: 3px;")
        self._dot.hide()
        title_row.addWidget(self._dot)
        self._unsaved = QLabel("Unsaved", self)
        self._unsaved.setObjectName("Faint")
        self._unsaved.setStyleSheet("font-size: 10px;")
        self._unsaved.hide()
        title_row.addWidget(self._unsaved)
        title_row.addStretch(1)
        title_col.addLayout(title_row)
        self._path = EllipsisLabel("", self)
        self._path.setObjectName("DocPath")
        title_col.addWidget(self._path)
        layout.addLayout(title_col, 1)

        self.search_btn = icon_button("search", "Search in document  (Ctrl+F)", size=17, button_size=32)
        self.search_btn.clicked.connect(self.searchRequested)
        layout.addWidget(self.search_btn)
        self.theme_btn = icon_button("moon", "Switch to dark mode", size=17, button_size=32)
        self.theme_btn.clicked.connect(self.themeRequested)
        layout.addWidget(self.theme_btn)
        settings = icon_button("settings", "Preferences", size=17, button_size=32)
        settings.clicked.connect(self.settingsRequested)
        layout.addWidget(settings)
        self.menu_btn = icon_button("ellipsis", "Application menu", size=17, button_size=32)
        self.menu_btn.clicked.connect(self.menuRequested)
        layout.addWidget(self.menu_btn)
        layout.addSpacing(2)
        window_sep = QFrame(self)
        window_sep.setFixedSize(1, 22)
        window_sep.setStyleSheet(f"background: {palette().border};")
        layout.addWidget(window_sep)
        self.minimize_btn = icon_button(
            "minus", "Minimize window  (Ctrl+M)", size=15, button_size=30,
            object_name="WindowControl",
        )
        self.minimize_btn.clicked.connect(self.minimizeRequested)
        layout.addWidget(self.minimize_btn)
        self.maximize_btn = icon_button(
            "maximize", "Maximize or restore window  (Ctrl+Shift+M)", size=15,
            button_size=30, object_name="WindowControl",
        )
        self.maximize_btn.clicked.connect(self.maximizeRequested)
        layout.addWidget(self.maximize_btn)
        self.close_btn = icon_button(
            "x", "Close window", size=15, button_size=30, object_name="WindowControl",
        )
        self.close_btn.clicked.connect(self.closeRequested)
        layout.addWidget(self.close_btn)
        self._settings_btn = settings
        self._window_sep = window_sep

    def refresh_theme(self) -> None:
        self._logo.setPixmap(icons.logo_pixmap(27))
        self._sep.setStyleSheet(f"background: {palette().border};")
        self.search_btn.setIcon(icons.icon("search"))
        self.theme_btn.setIcon(
            icons.icon("sun") if palette().is_dark else icons.icon("moon")
        )
        self._settings_btn.setIcon(icons.icon("settings"))
        self.menu_btn.setIcon(icons.icon("ellipsis"))
        self.minimize_btn.setIcon(icons.icon("minus"))
        self.maximize_btn.setIcon(icons.icon("maximize"))
        self.close_btn.setIcon(icons.icon("x"))
        self._window_sep.setStyleSheet(f"background: {palette().border};")

    def set_document(self, title: str, path: str = "", modified: bool = False) -> None:
        self._title.setText(title)
        self._path.setText(path)
        self._path.setVisible(bool(path))
        self._dot.setVisible(modified)
        self._unsaved.setVisible(modified)

    def set_theme(self, mode: str) -> None:
        if mode == "dark":
            self.theme_btn.setIcon(icons.icon("sun"))
            self.theme_btn.setToolTip("Switch to light mode")
        else:
            self.theme_btn.setIcon(icons.icon("moon"))
            self.theme_btn.setToolTip("Switch to dark mode")

    def menu_global_rect(self):
        return self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft())


class ModeBar(QFrame):
    modeSelected = Signal(str)
    moreRequested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ModeBar")
        self.setFixedHeight(42)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(13, 0, 10, 0)
        layout.setSpacing(0)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, QToolButton] = {}
        self._doc_modes: list[str] = []
        self._hidden: set[str] = set()
        self._reflowing = False
        for key, icon_name, label in MODES:
            btn = mode_button(icon_name, label)
            btn.setProperty("modeKey", key)
            btn.clicked.connect(lambda _=False, k=key: self.modeSelected.emit(k))
            self._group.addButton(btn)
            self._buttons[key] = btn
            layout.addWidget(btn)
            if key != "home":
                self._doc_modes.append(key)
        layout.addStretch(1)
        more = icon_button("ellipsis", "More tools", size=17, button_size=30)
        more.clicked.connect(self.moreRequested)
        layout.addWidget(more)
        self._more = more
        self._buttons["home"].setChecked(True)

    def set_mode(self, mode: str) -> None:
        btn = self._buttons.get(mode)
        if btn:
            btn.setChecked(True)
            if mode in self._hidden:
                self._apply_overflow(force_active=mode)

    def set_has_document(self, has_doc: bool) -> None:
        for key in self._doc_modes:
            self._buttons[key].setEnabled(has_doc)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_overflow()

    def _apply_overflow(self, force_active: str | None = None) -> None:
        """Hide low-priority modes instead of letting the bar clip them.

        Every mode also lives in the tools menu, so nothing becomes
        unreachable when the window is narrow.
        """
        if self._reflowing:
            return
        self._reflowing = True
        try:
            budget = self.width() - 23 - self._more.width() - 4
            active = force_active
            if active is None:
                active = next(
                    (key for key, btn in self._buttons.items() if btn.isChecked()),
                    "home",
                )
            forced = {"home", active}
            reserved = sum(
                self._buttons[key].sizeHint().width()
                for key in forced
                if key in self._buttons
            )
            available = max(0, budget - reserved)
            used = 0
            changed = False
            for key, _icon_name, _label in MODES:
                btn = self._buttons.get(key)
                if btn is None:
                    continue
                if key in forced:
                    fits = True
                else:
                    need = btn.sizeHint().width()
                    fits = used + need <= available
                    if fits:
                        used += need
                visible = bool(fits)
                if visible == (key not in self._hidden):
                    continue
                btn.setVisible(visible)
                if visible:
                    self._hidden.discard(key)
                else:
                    self._hidden.add(key)
                changed = True
            if changed:
                self.updateGeometry()
        finally:
            self._reflowing = False

    def refresh_theme(self) -> None:
        for key, icon_name, _label in MODES:
            btn = self._buttons.get(key)
            if btn is not None:
                btn.setIcon(icons.icon(icon_name))
        self._more.setIcon(icons.icon("ellipsis"))

    def more_global_rect(self):
        return self._more.mapToGlobal(self._more.rect().bottomLeft())


class ContextToolbar(QFrame):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("ContextBar")
        self.setFixedHeight(47)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(12, 0, 14, 0)
        self._layout.setSpacing(2)
        self._buttons: dict[str, QToolButton] = {}
        self._groups: list[QButtonGroup] = []
        self._label_buttons: list[tuple[QToolButton, str]] = []
        self._normal_sizes: dict[QToolButton, int] = {}
        self._compact = False
        self._reflowing = False
        self._hint_title = QLabel("", self)
        self._hint_title.setObjectName("SmallCaps")
        self._hint_detail = EllipsisLabel("", self)
        self._hint_detail.setObjectName("Hint")
        self._hint_detail.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._hint_detail.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def clear(self) -> None:
        keep = {self._hint_title, self._hint_detail}
        while self._layout.count():
            item = self._layout.takeAt(0)
            w = item.widget()
            if w is not None:
                if w in keep:
                    continue
                # Take the old control out of the layout and hide it before the
                # deferred delete. Leaving a visible child in place until the
                # event loop catches up can paint stale controls over the new
                # toolbar after a mode switch.
                w.hide()
                w.deleteLater()
        self._buttons.clear()
        self._label_buttons.clear()
        self._normal_sizes.clear()
        self._compact = False
        for group in self._groups:
            group.deleteLater()
        self._groups.clear()

    def add_button(
        self,
        key: str,
        icon_name: str,
        text: str,
        tooltip: str,
        callback,
        *,
        checkable: bool = False,
        checked: bool = False,
        label: bool = True,
        accent: bool = False,
    ) -> QToolButton:
        btn = toolbar_button(
            icon_name,
            text,
            tooltip,
            checkable=checkable,
            label=label,
            color=palette().accent if accent else None,
        )
        btn.setChecked(checked)
        btn.clicked.connect(lambda _=False: callback())
        self._layout.addWidget(btn)
        self._buttons[key] = btn
        if label:
            self._label_buttons.append((btn, text))
            self._normal_sizes[btn] = btn.sizeHint().width()
        return btn

    def add_icon(
        self,
        key: str,
        icon_name: str,
        tooltip: str,
        callback,
        *,
        checkable: bool = False,
        checked: bool = False,
    ) -> QToolButton:
        btn = toolbar_button(icon_name, "", tooltip, checkable=checkable, label=False)
        btn.setIconSize(QSize(18, 18))
        btn.setFixedSize(31, 30)
        btn.setChecked(checked)
        btn.clicked.connect(lambda _=False: callback())
        self._layout.addWidget(btn)
        self._buttons[key] = btn
        return btn

    def add_separator(self) -> None:
        spacer = QWidget(self)
        spacer.setFixedWidth(7)
        self._layout.addWidget(spacer)
        line = QFrame(self)
        line.setObjectName("VDivider")
        line.setFixedWidth(1)
        line.setFixedHeight(19)
        line.setStyleSheet(f"background: {palette().border};")
        self._layout.addWidget(line)
        spacer2 = QWidget(self)
        spacer2.setFixedWidth(7)
        self._layout.addWidget(spacer2)

    def add_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)

    def add_stretch(self) -> None:
        self._layout.addStretch(1)

    def set_hint(self, title: str, detail: str) -> None:
        self._hint_title.setText(title.upper())
        self._hint_detail.setText(detail)

    def finish(self) -> None:
        self._hint_title.setParent(self)
        self._hint_detail.setParent(self)
        self._layout.addStretch(1)
        self._layout.addWidget(self._hint_title)
        self._layout.addWidget(self._hint_detail)
        self._update_compact()

    def button(self, key: str) -> QToolButton | None:
        return self._buttons.get(key)

    def set_enabled(self, key: str, enabled: bool) -> None:
        btn = self._buttons.get(key)
        if btn is not None:
            btn.setEnabled(enabled)

    def set_checked(self, key: str, checked: bool) -> None:
        btn = self._buttons.get(key)
        if btn is not None:
            btn.setChecked(checked)

    def set_text(self, key: str, text: str) -> None:
        btn = self._buttons.get(key)
        if btn is not None:
            btn.setText(text)

    def set_tool_group(self, mapping: dict[str, str], active: str) -> None:
        """Group already-created buttons and mark the active tool.

        Button click handlers are connected when the buttons are added, so this
        only handles visual exclusivity. It intentionally does not connect a
        second handler (which would run every tool callback twice).
        """
        group = QButtonGroup(self)
        group.setExclusive(True)
        self._groups.append(group)
        for key in mapping:
            btn = self._buttons.get(key)
            if btn:
                btn.setCheckable(True)
                group.addButton(btn)
        if active in mapping:
            self._buttons[active].setChecked(True)

    def _required_width(self, compact: bool) -> int:
        """Return the width needed with labels (or icon-only) in the layout."""
        margins = self._layout.contentsMargins()
        widths: list[int] = []
        for index in range(self._layout.count()):
            widget = self._layout.itemAt(index).widget()
            if widget is None:
                continue
            if widget is self._hint_title or widget is self._hint_detail:
                if compact:
                    continue
                widths.append(widget.sizeHint().width())
            elif widget in self._normal_sizes:
                widths.append(31 if compact else self._normal_sizes[widget])
            else:
                widths.append(widget.sizeHint().width())
        spacing = self._layout.spacing() * max(0, len(widths) - 1)
        return margins.left() + margins.right() + sum(widths) + spacing

    def _apply_compact(self, compact: bool) -> None:
        for btn, text in self._label_buttons:
            btn.setToolButtonStyle(
                Qt.ToolButtonIconOnly if compact else Qt.ToolButtonTextBesideIcon
            )
            btn.setText("" if compact else text)
            btn.updateGeometry()
        # The hint is useful but the actions take priority on a narrow window.
        self._hint_title.setVisible(not compact)
        self._hint_detail.setVisible(not compact)
        self._compact = compact
        self._layout.activate()
        self.updateGeometry()

    def _update_compact(self) -> None:
        if self._reflowing or not self._label_buttons:
            return
        self._reflowing = True
        try:
            self._apply_compact(self._required_width(False) > self.width())
        finally:
            self._reflowing = False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._update_compact()


class PageNumberEdit(QLineEdit):
    """Compact page field.

    Qt collapses the line edit of a buttonless QSpinBox to one pixel, so this
    small editor provides the same commit-on-enter/focus-out behaviour.
    """

    valueChanged = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._minimum = 1
        self._maximum = 1
        self._value = 1
        self._validator = QIntValidator(1, 1, self)
        self.setValidator(self._validator)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedWidth(36)
        self.setToolTip("Current page — type a page number and press Enter")
        self.editingFinished.connect(self._commit)

    def setRange(self, minimum: int, maximum: int) -> None:  # noqa: N802
        self._minimum = max(1, int(minimum))
        self._maximum = max(self._minimum, int(maximum))
        self._validator.setRange(self._minimum, self._maximum)
        self.setValue(self._value)

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:  # noqa: N802
        try:
            clamped = max(self._minimum, min(int(value), self._maximum))
        except (TypeError, ValueError):
            clamped = self._minimum
        self._value = clamped
        self.setText(str(clamped))

    def _commit(self) -> None:
        try:
            value = int(self.text().strip())
        except (TypeError, ValueError):
            value = self._value
        value = max(self._minimum, min(value, self._maximum))
        self.setText(str(value))
        if value != self._value:
            self._value = value
            self.valueChanged.emit(value)


class StatusBar(QFrame):
    pageRequested = Signal(int)
    firstRequested = Signal()
    prevRequested = Signal()
    nextRequested = Signal()
    lastRequested = Signal()
    zoomInRequested = Signal()
    zoomOutRequested = Signal()
    zoomRequested = Signal(float)
    fitWidthRequested = Signal()
    fitPageRequested = Signal()
    layoutRequested = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StatusBar")
        self.setFixedHeight(34)
        self._updating = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 12, 0)
        layout.setSpacing(3)

        # Persistent bottom-left watermark/credit. Kept deliberately visible in
        # both themes instead of fading into the status bar.
        self.credit = QLabel(f"CodedBy:{APP_CREDIT.replace(' ', '')}", self)
        self.credit.setObjectName("Credit")
        self.credit.setToolTip("PDF Studio — coded by Sandeep Lohani")
        self.credit.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.credit)
        layout.addSpacing(9)

        self.first_btn = icon_button("chevron-left", "First page", size=13, button_size=24)
        self.first_btn.clicked.connect(self.firstRequested)
        layout.addWidget(self.first_btn)
        self.prev_btn = icon_button("chevron-up", "Previous page", size=13, button_size=24)
        self.prev_btn.clicked.connect(self.prevRequested)
        layout.addWidget(self.prev_btn)

        page_box = QWidget(self)
        page_box.setFixedHeight(26)
        pl = QHBoxLayout(page_box)
        pl.setContentsMargins(2, 0, 2, 0)
        pl.setSpacing(4)
        pglabel = QLabel("Page", page_box)
        pglabel.setObjectName("Faint")
        pl.addWidget(pglabel)
        self.page_spin = PageNumberEdit(page_box)
        self.page_spin.setObjectName("PageSpin")
        self.page_spin.setRange(1, 1)
        self.page_spin.setAlignment(Qt.AlignCenter)
        self.page_spin.valueChanged.connect(self._on_page_spin)
        pl.addWidget(self.page_spin)
        self.page_total = QLabel("of 1", page_box)
        self.page_total.setObjectName("Faint")
        pl.addWidget(self.page_total)
        layout.addWidget(page_box)

        self.next_btn = icon_button("chevron-down", "Next page", size=13, button_size=24)
        self.next_btn.clicked.connect(self.nextRequested)
        layout.addWidget(self.next_btn)
        self.last_btn = icon_button("chevron-right", "Last page", size=13, button_size=24)
        self.last_btn.clicked.connect(self.lastRequested)
        layout.addWidget(self.last_btn)

        sep = QFrame(self)
        sep.setFixedSize(1, 18)
        sep.setStyleSheet(f"background: {palette().border};")
        layout.addSpacing(7)
        layout.addWidget(sep)
        self._sep = sep
        layout.addSpacing(7)
        self.status_label = QLabel("Ready", self)
        self.status_label.setObjectName("Faint")
        self.spinner = Spinner(self)
        layout.addWidget(self.spinner)
        layout.addWidget(self.status_label)
        layout.addStretch(1)

        self.layout_combo = QComboBox(self)
        self.layout_combo.addItem("Continuous")
        self.layout_combo.addItem("Single page")
        self.layout_combo.setFixedWidth(112)
        self.layout_combo.currentTextChanged.connect(self._on_layout)
        self.layout_combo.setToolTip("Page layout")
        layout.addWidget(self.layout_combo)
        layout.addSpacing(6)

        sep2 = QFrame(self)
        sep2.setFixedSize(1, 18)
        sep2.setStyleSheet(f"background: {palette().border};")
        layout.addWidget(sep2)
        self._sep2 = sep2
        layout.addSpacing(4)

        self.zoom_out_btn = icon_button("zoom-out", "Zoom out  (Ctrl+-)", size=14, button_size=26)
        self.zoom_out_btn.clicked.connect(self.zoomOutRequested)
        layout.addWidget(self.zoom_out_btn)
        self.zoom_combo = QComboBox(self)
        self.zoom_combo.setEditable(True)
        self.zoom_combo.setFixedWidth(78)
        self.zoom_combo.setInsertPolicy(QComboBox.NoInsert)
        for z in (50, 75, 90, 100, 110, 125, 150, 175, 200, 300, 400):
            self.zoom_combo.addItem(f"{z}%", z)
        self.zoom_combo.setCurrentText("100%")
        self.zoom_combo.lineEdit().setAlignment(Qt.AlignCenter)
        self.zoom_combo.lineEdit().editingFinished.connect(self._on_zoom_text)
        self.zoom_combo.activated.connect(lambda _=0: self._on_zoom_text())
        layout.addWidget(self.zoom_combo)
        self.zoom_in_btn = icon_button("zoom-in", "Zoom in  (Ctrl++)", size=14, button_size=26)
        self.zoom_in_btn.clicked.connect(self.zoomInRequested)
        layout.addWidget(self.zoom_in_btn)
        self.fit_width_btn = icon_button("maximize", "Fit width", size=14, button_size=26)
        self.fit_width_btn.clicked.connect(self.fitWidthRequested)
        layout.addWidget(self.fit_width_btn)
        self.fit_page_btn = icon_button("scan", "Fit page", size=14, button_size=26)
        self.fit_page_btn.clicked.connect(self.fitPageRequested)
        layout.addWidget(self.fit_page_btn)

        self.set_document(1, 0, False)

    def _on_page_spin(self, value: int) -> None:
        if self._updating:
            return
        self.pageRequested.emit(value - 1)

    def _on_layout(self, text: str) -> None:
        if self._updating:
            return
        self.layoutRequested.emit("single" if text == "Single page" else "continuous")

    def set_layout_text(self, mode: str) -> None:
        self._updating = True
        self.layout_combo.setCurrentText("Single page" if mode == "single" else "Continuous")
        self._updating = False

    def _on_zoom_text(self) -> None:
        if self._updating:
            return
        text = self.zoom_combo.currentText().strip().replace("%", "").strip()
        try:
            value = float(text)
        except ValueError:
            return
        value = max(20, min(400, value))
        self.zoomRequested.emit(value / 100.0)

    def set_zoom(self, zoom: float) -> None:
        self._updating = True
        self.zoom_combo.setCurrentText(f"{round(zoom * 100)}%")
        self._updating = False

    def set_document(self, page_count: int, current: int, enabled: bool = True) -> None:
        self._updating = True
        self.page_spin.setRange(1, max(1, page_count))
        self.page_spin.setValue(max(1, min(current + 1, page_count)))
        self.page_total.setText(f"of {page_count}")
        self._updating = False
        for w in (
            self.first_btn,
            self.prev_btn,
            self.next_btn,
            self.last_btn,
            self.page_spin,
            self.layout_combo,
            self.zoom_out_btn,
            self.zoom_combo,
            self.zoom_in_btn,
            self.fit_width_btn,
            self.fit_page_btn,
        ):
            w.setEnabled(enabled)

    def set_current_page(self, page: int, page_count: int) -> None:
        self._updating = True
        self.page_spin.setRange(1, max(1, page_count))
        self.page_spin.setValue(max(1, min(page + 1, page_count)))
        self.page_total.setText(f"of {page_count}")
        self._updating = False

    def set_status(self, text: str, busy: bool = False) -> None:
        self.status_label.setText(text)
        if busy:
            self.spinner.start()
        else:
            self.spinner.stop()

    def set_selection_status(self, chars: int) -> None:
        if chars > 0:
            self.set_status(f"{chars} characters selected", busy=False)
        else:
            self.set_status("Ready", busy=False)

    def refresh_theme(self) -> None:
        mapping = {
            self.first_btn: "chevron-left",
            self.prev_btn: "chevron-up",
            self.next_btn: "chevron-down",
            self.last_btn: "chevron-right",
            self.zoom_out_btn: "zoom-out",
            self.zoom_in_btn: "zoom-in",
            self.fit_width_btn: "maximize",
            self.fit_page_btn: "scan",
        }
        for button, name in mapping.items():
            button.setIcon(icons.icon(name))
        self._sep.setStyleSheet(f"background: {palette().border};")
        self._sep2.setStyleSheet(f"background: {palette().border};")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not hasattr(self, "layout_combo"):
            return
        # Drop the optional controls before they are squeezed into each other;
        # zoom and page navigation stay reachable at every width.
        width = self.width()
        self.layout_combo.setVisible(width >= 940)
        self.fit_width_btn.setVisible(width >= 860)
        self.fit_page_btn.setVisible(width >= 860)
