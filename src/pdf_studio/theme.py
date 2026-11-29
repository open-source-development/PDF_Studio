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

"""Design tokens and the application stylesheet.

One restrained neutral base, one teal accent. Saturated colour is reserved for
primary actions, selection, links, and focus - never for decoration.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication

ASSET_DIR = Path(__file__).resolve().parent / "assets" / "icons"


@dataclass(frozen=True)
class Palette:
    name: str
    window: str
    chrome: str
    canvas: str
    panel: str
    panel_alt: str
    text: str
    muted: str
    faint: str
    border: str
    border_strong: str
    accent: str
    accent_hover: str
    accent_soft: str
    accent_text: str
    danger: str
    danger_soft: str
    warning: str
    success: str
    hover: str
    pressed: str
    page: str
    shadow: str
    search: str
    search_active: str
    is_dark: bool = False


LIGHT = Palette(
    name="light",
    window="#f4f2ee",
    chrome="#fbfaf7",
    canvas="#e7e4de",
    panel="#faf9f6",
    panel_alt="#f0ede7",
    text="#211f1b",
    muted="#6d6961",
    faint="#969187",
    border="#ded9d0",
    border_strong="#c8c1b6",
    accent="#2c6a63",
    accent_hover="#235851",
    accent_soft="#dcebe7",
    accent_text="#ffffff",
    danger="#b0443b",
    danger_soft="#f6e3e0",
    warning="#9b671f",
    success="#3f7a59",
    hover="#eeeae3",
    pressed="#e4dfd6",
    page="#ffffff",
    shadow="rgba(31, 29, 25, 38)",
    search="#f3cf74",
    search_active="#e8a93c",
)

DARK = Palette(
    name="dark",
    window="#1a1b1a",
    chrome="#222422",
    canvas="#131413",
    panel="#212321",
    panel_alt="#2a2d2a",
    text="#ece9e3",
    muted="#aaa59b",
    faint="#7f7b72",
    border="#373a36",
    border_strong="#4a4e48",
    accent="#79bdb4",
    accent_hover="#90d0c7",
    accent_soft="#243e3a",
    accent_text="#0f211e",
    danger="#e08b83",
    danger_soft="#3a2725",
    warning="#d5a35f",
    success="#8bc4a2",
    hover="#2d302c",
    pressed="#363a35",
    page="#fbfbf8",
    shadow="rgba(0, 0, 0, 110)",
    search="#c49a3d",
    search_active="#e0ac45",
    is_dark=True,
)

UI_FONT_CANDIDATES = ("IBM Plex Sans", "Inter", "Cantarell", "Noto Sans", "DejaVu Sans")


def pick_ui_font() -> str:
    families = set(QFontDatabase.families())
    for candidate in UI_FONT_CANDIDATES:
        if candidate in families:
            return candidate
    return QApplication.font().family()


def build_stylesheet(p: Palette) -> str:
    check_icon = (
        ASSET_DIR / ("check-on-light.svg" if p.name == "light" else "check-on-dark.svg")
    ).as_posix()
    return f"""
    * {{
        outline: none;
    }}
    QWidget {{
        color: {p.text};
        font-size: 13px;
    }}
    QMainWindow, QWidget#AppRoot, QDialog {{
        background: {p.window};
    }}
    QToolTip {{
        background: {p.text};
        color: {p.chrome};
        border: 1px solid {p.text};
        padding: 5px 7px;
        border-radius: 5px;
        font-size: 12px;
    }}
    QFrame#HeaderBar {{
        background: {p.chrome};
        border-bottom: 1px solid {p.border};
    }}
    QFrame#ModeBar {{
        background: {p.chrome};
        border-bottom: 1px solid {p.border};
    }}
    QFrame#ContextBar {{
        background: {p.chrome};
        border-bottom: 1px solid {p.border};
    }}
    QFrame#StatusBar {{
        background: {p.chrome};
        border-top: 1px solid {p.border};
    }}
    QFrame#Panel {{
        background: {p.panel};
        border: none;
    }}
    QFrame#PanelBorderLeft {{
        background: {p.panel};
        border-left: 1px solid {p.border};
    }}
    QFrame#PanelBorderRight {{
        background: {p.panel};
        border-right: 1px solid {p.border};
    }}
    QLabel {{
        background: transparent;
    }}
    QLabel#BrandName {{
        font-size: 15px;
        font-weight: 600;
    }}
    QLabel#BrandSub {{
        color: {p.faint};
        font-size: 10px;
        font-weight: 600;
    }}
    QLabel#DocTitle {{
        font-size: 13px;
        font-weight: 600;
    }}
    QLabel#DocPath {{
        color: {p.faint};
        font-size: 11px;
    }}
    QLabel#PanelTitle {{
        font-size: 12px;
        font-weight: 600;
    }}
    QLabel#SmallCaps {{
        color: {p.faint};
        font-size: 10px;
        font-weight: 600;
    }}
    QLabel#Muted {{
        color: {p.muted};
    }}
    QLabel#Faint {{
        color: {p.faint};
    }}
    QLabel#Hint {{
        color: {p.faint};
        font-size: 12px;
    }}
    QLabel#Credit {{
        color: {p.accent};
        background: {p.accent_soft};
        border: 1px solid {p.accent};
        border-radius: 4px;
        padding: 1px 7px;
        font-size: 11px;
        font-weight: 700;
        letter-spacing: 0.4px;
    }}
    QLabel#SectionTitle {{
        font-size: 18px;
        font-weight: 600;
    }}
    QLabel#HeroTitle {{
        font-size: 30px;
        font-weight: 600;
    }}
    QLabel#HeroTitle[compact="true"] {{
        font-size: 23px;
    }}
    QLabel#Error {{
        color: {p.danger};
    }}
    QLabel#Success {{
        color: {p.success};
    }}
    QToolButton {{
        background: transparent;
        border: 1px solid transparent;
        border-radius: 6px;
        padding: 5px 7px;
        color: {p.text};
    }}
    QToolButton:hover {{
        background: {p.hover};
    }}
    QToolButton:pressed {{
        background: {p.pressed};
    }}
    QToolButton:checked {{
        background: {p.accent_soft};
        color: {p.accent};
    }}
    QToolButton:disabled {{
        color: {p.faint};
    }}
    QToolButton#ToolbarButton {{
        padding: 5px 7px;
        font-size: 12px;
    }}
    QToolButton#IconButton {{
        padding: 6px;
        border-radius: 6px;
    }}
    QToolButton#ModeButton {{
        padding: 9px 13px;
        border: none;
        border-bottom: 2px solid transparent;
        border-radius: 0;
        color: {p.muted};
        font-size: 12px;
        font-weight: 500;
    }}
    QToolButton#ModeButton:hover {{
        background: {p.hover};
        color: {p.text};
    }}
    QToolButton#ModeButton:checked {{
        color: {p.accent};
        border-bottom: 2px solid {p.accent};
        background: transparent;
        font-weight: 600;
    }}
    QToolButton#ModeButton:disabled {{
        color: {p.faint};
        background: transparent;
    }}
    QToolButton#RailButton {{
        padding: 8px;
        border: none;
        border-left: 2px solid transparent;
        border-radius: 0;
        margin: 2px 0;
    }}
    QToolButton#RailButton:checked {{
        background: {p.accent_soft};
        border-left: 2px solid {p.accent};
        color: {p.accent};
    }}
    QPushButton {{
        background: {p.panel};
        border: 1px solid {p.border_strong};
        border-radius: 6px;
        padding: 6px 12px;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background: {p.hover};
        border-color: {p.faint};
    }}
    QPushButton:pressed {{
        background: {p.pressed};
    }}
    QPushButton:disabled {{
        color: {p.faint};
        border-color: {p.border};
    }}
    QPushButton#Primary {{
        background: {p.accent};
        color: {p.accent_text};
        border: 1px solid {p.accent};
        font-weight: 600;
    }}
    QPushButton#Primary:hover {{
        background: {p.accent_hover};
        border-color: {p.accent_hover};
    }}
    QPushButton#Primary:pressed {{
        background: {p.accent_hover};
    }}
    QPushButton#Quiet {{
        background: transparent;
        border: 1px solid transparent;
        color: {p.muted};
        padding: 4px 8px;
    }}
    QPushButton#Quiet:hover {{
        background: {p.hover};
        color: {p.text};
    }}
    QPushButton#Danger {{
        color: {p.danger};
        border-color: {p.danger};
        background: transparent;
    }}
    QPushButton#Danger:hover {{
        background: {p.danger_soft};
    }}
    QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
        background: {p.panel};
        border: 1px solid {p.border_strong};
        border-radius: 6px;
        padding: 5px 8px;
        selection-background-color: {p.accent};
        selection-color: {p.accent_text};
        min-height: 20px;
    }}
    QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{
        border-color: {p.faint};
    }}
    QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
        border-color: {p.accent};
    }}
    QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{
        color: {p.faint};
        background: {p.panel_alt};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 18px;
    }}
    QComboBox QAbstractItemView {{
        background: {p.panel};
        border: 1px solid {p.border_strong};
        border-radius: 6px;
        selection-background-color: {p.accent_soft};
        selection-color: {p.text};
        padding: 3px;
        outline: 0;
    }}
    QListWidget, QTreeWidget, QListWidget#Plain {{
        background: transparent;
        border: none;
        outline: none;
    }}
    QListWidget::item, QTreeWidget::item {{
        padding: 5px 4px;
        border-radius: 5px;
    }}
    QListWidget::item:hover, QTreeWidget::item:hover {{
        background: {p.hover};
    }}
    QListWidget::item:selected, QTreeWidget::item:selected {{
        background: {p.accent_soft};
        color: {p.text};
    }}
    QTreeWidget {{
        show-decoration-selected: 0;
    }}
    QHeaderView::section {{
        background: {p.panel_alt};
        color: {p.muted};
        border: none;
        border-bottom: 1px solid {p.border};
        padding: 5px;
        font-size: 11px;
    }}
    QTabWidget::pane {{
        border: none;
        background: transparent;
    }}
    QTabBar {{
        background: {p.chrome};
    }}
    QTabBar::tab {{
        background: transparent;
        color: {p.muted};
        border: none;
        border-top: 2px solid transparent;
        padding: 7px 14px 6px 14px;
        margin-right: 1px;
        font-size: 12px;
    }}
    QTabBar::tab:hover {{
        background: {p.hover};
        color: {p.text};
    }}
    QTabBar::tab:selected {{
        background: {p.panel};
        color: {p.text};
        border-top: 2px solid {p.accent};
    }}
    QTabBar::close-button {{
        image: none;
        width: 0;
        height: 0;
    }}
    QToolButton#TabClose {{
        background: transparent;
        border: none;
        border-radius: 4px;
        padding: 2px;
    }}
    QToolButton#TabClose:hover {{
        background: {p.hover};
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 11px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p.border_strong};
        min-height: 32px;
        border-radius: 4px;
        margin: 0 2px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p.faint};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 11px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {p.border_strong};
        min-width: 32px;
        border-radius: 4px;
        margin: 2px 0;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0;
    }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
        background: transparent;
    }}
    QMenu {{
        background: {p.panel};
        border: 1px solid {p.border_strong};
        border-radius: 8px;
        padding: 5px;
    }}
    QMenu::item {{
        padding: 6px 26px 6px 12px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background: {p.accent_soft};
        color: {p.text};
    }}
    QMenu::item:disabled {{
        color: {p.faint};
    }}
    QMenu::separator {{
        height: 1px;
        background: {p.border};
        margin: 5px 8px;
    }}
    QMenu::icon {{
        padding-left: 8px;
    }}
    QSplitter::handle {{
        background: {p.border};
        width: 1px;
        height: 1px;
    }}
    QSplitter::handle:hover {{
        background: {p.border_strong};
    }}
    QPlainTextEdit, QTextEdit {{
        background: {p.panel};
        border: 1px solid {p.border_strong};
        border-radius: 6px;
        padding: 5px;
        selection-background-color: {p.accent};
        selection-color: {p.accent_text};
    }}
    QPlainTextEdit:focus, QTextEdit:focus {{
        border-color: {p.accent};
    }}
    QCheckBox {{
        spacing: 7px;
    }}
    QCheckBox::indicator {{
        width: 15px;
        height: 15px;
        border: 1px solid {p.border_strong};
        border-radius: 3px;
        background: {p.panel};
    }}
    QCheckBox::indicator:checked {{
        background: {p.accent};
        border-color: {p.accent};
        image: url("{check_icon}");
    }}
    QRadioButton {{
        spacing: 7px;
    }}
    QProgressBar {{
        background: {p.panel_alt};
        border: none;
        border-radius: 3px;
        height: 6px;
        text-align: center;
        color: transparent;
    }}
    QProgressBar::chunk {{
        background: {p.accent};
        border-radius: 3px;
    }}
    QGroupBox {{
        border: 1px solid {p.border};
        border-radius: 8px;
        margin-top: 12px;
        padding: 14px 10px 10px 10px;
        font-weight: 600;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 4px;
        color: {p.muted};
        font-size: 11px;
        font-weight: 600;
    }}
    QDialogButtonBox QPushButton {{
        min-width: 72px;
    }}
    QFrame#HomeDrop {{
        background: {p.panel};
        border: 1px dashed {p.border_strong};
        border-radius: 10px;
    }}
    QFrame#HomeDrop[dragActive="true"] {{
        border: 1px dashed {p.accent};
        background: {p.accent_soft};
    }}
    QFrame#ToolTile {{
        background: {p.panel};
        border: 1px solid {p.border};
        border-radius: 8px;
    }}
    QFrame#ToolTile:hover {{
        background: {p.hover};
        border-color: {p.accent};
    }}
    QLabel#ToolIcon {{
        background: {p.accent_soft};
        border-radius: 6px;
    }}
    QLabel#ToolTileTitle {{
        font-size: 13px;
        font-weight: 600;
        color: {p.text};
    }}
    QLabel#ToolTileDesc {{
        color: {p.muted};
        font-size: 12px;
    }}
    QFrame#RecentRow {{
        background: transparent;
        border-radius: 7px;
    }}
    QFrame#RecentCard {{
        background: {p.chrome};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}
    QFrame#RecentCard:hover {{
        border-color: {p.accent};
        background: {p.hover};
    }}
    QFrame#Divider {{
        background: {p.border};
        max-height: 1px;
        min-height: 1px;
        border: none;
    }}
    QFrame#VDivider {{
        background: {p.border};
        max-width: 1px;
        min-width: 1px;
        border: none;
    }}
    QFrame#Card {{
        background: {p.panel};
        border: 1px solid {p.border};
        border-radius: 10px;
    }}
    QLabel#Badge {{
        background: {p.panel_alt};
        border: 1px solid {p.border};
        border-radius: 9px;
        color: {p.muted};
        padding: 1px 7px;
        font-size: 10px;
    }}
    QLabel#AccentBadge {{
        background: {p.accent_soft};
        border-radius: 9px;
        color: {p.accent};
        padding: 1px 7px;
        font-size: 10px;
        font-weight: 600;
    }}
    QScrollArea#HomeScroll {{
        background: {p.canvas};
    }}
    QWidget#HomeCanvas {{
        background: {p.canvas};
    }}
    QWidget#CanvasViewport {{
        background: {p.canvas};
    }}
    QListWidget#ThumbList {{
        background: transparent;
        padding: 2px;
    }}
    QListWidget#ThumbList::item {{
        border-radius: 5px;
        padding: 5px;
        margin: 2px;
    }}
    QListWidget#ThumbList::item:selected {{
        background: {p.accent_soft};
    }}
    QListWidget#PageGrid {{
        background: {p.canvas};
        border: none;
    }}
    QListWidget#PageGrid::item {{
        background: {p.panel};
        border: 1px solid {p.border};
        border-radius: 6px;
        padding: 7px;
        margin: 8px;
    }}
    QListWidget#PageGrid::item:selected {{
        border: 2px solid {p.accent};
        background: {p.accent_soft};
    }}
    QListWidget#CommentList::item {{
        padding: 7px 5px;
        border-bottom: 1px solid {p.border};
        border-radius: 0;
    }}
    QLineEdit#SearchInput {{
        background: {p.panel_alt};
        border: 1px solid {p.border};
        padding-left: 26px;
    }}
    QLabel#ZoomLabel {{
        color: {p.muted};
        font-size: 12px;
        min-width: 44px;
    }}
    QLineEdit#PageSpin {{
        padding: 0 2px;
        min-height: 18px;
        background: {p.panel};
    }}
    QFrame#Toast {{
        background: {p.text};
        border-radius: 8px;
    }}
    QFrame#ToastHost {{
        background: transparent;
        border: none;
    }}
    QFrame#Toast QLabel {{
        color: {p.chrome};
        font-size: 12px;
    }}
    QToolBar {{
        background: {p.chrome};
        border: none;
    }}
    """


_current_palette: Palette = LIGHT


def palette() -> Palette:
    return _current_palette


def apply_theme(app: QApplication, mode: str) -> Palette:
    global _current_palette
    p = DARK if mode == "dark" else LIGHT
    _current_palette = p

    family = pick_ui_font()
    font = QFont(family, 10)
    font.setStyleStrategy(QFont.PreferAntialias)
    app.setFont(font)

    qpalette = QPalette()
    qpalette.setColor(QPalette.Window, QColor(p.window))
    qpalette.setColor(QPalette.WindowText, QColor(p.text))
    qpalette.setColor(QPalette.Base, QColor(p.panel))
    qpalette.setColor(QPalette.AlternateBase, QColor(p.panel_alt))
    qpalette.setColor(QPalette.ToolTipBase, QColor(p.text))
    qpalette.setColor(QPalette.ToolTipText, QColor(p.chrome))
    qpalette.setColor(QPalette.Text, QColor(p.text))
    qpalette.setColor(QPalette.Button, QColor(p.panel))
    qpalette.setColor(QPalette.ButtonText, QColor(p.text))
    qpalette.setColor(QPalette.BrightText, QColor(p.danger))
    qpalette.setColor(QPalette.Highlight, QColor(p.accent))
    qpalette.setColor(QPalette.HighlightedText, QColor(p.accent_text))
    qpalette.setColor(QPalette.PlaceholderText, QColor(p.faint))
    qpalette.setColor(QPalette.Link, QColor(p.accent))
    qpalette.setColor(QPalette.Disabled, QPalette.Text, QColor(p.faint))
    qpalette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(p.faint))
    app.setPalette(qpalette)
    app.setStyleSheet(build_stylesheet(p))

    # Icons are palette-aware; drop the cache so they re-render in the new colour.
    from pdf_studio import icons

    icons.clear_cache()
    return p
