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

"""Palette-aware SVG icons.

Icons come from Lucide (ISC). We recolour them at load time instead of shipping
duplicate light/dark assets. QIcon On/Disabled modes are populated explicitly so
checked toolbar buttons get an accent icon.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

_ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"
_BRAND_DIR = Path(__file__).resolve().parent / "assets" / "branding"


def has_icon(name: str) -> bool:
    """Return whether the named local SVG asset is available."""
    return (_ICON_DIR / f"{name}.svg").is_file()


def _read_svg(name: str) -> str:
    path = _ICON_DIR / f"{name}.svg"
    if not path.exists():
        # A small, deliberate fallback rather than an emoji or a blank cell.
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="1.8" stroke-linecap="round">'
            '<rect x="4" y="4" width="16" height="16" rx="3"/></svg>'
        )
    return path.read_text(encoding="utf-8")


@lru_cache(maxsize=512)
def _svg_for(name: str, color: str) -> QByteArray:
    svg = _read_svg(name).replace("currentColor", color)
    svg = svg.replace('stroke-width="2"', 'stroke-width="1.8"')
    return QByteArray(svg.encode("utf-8"))


@lru_cache(maxsize=1024)
def _pixmap(name: str, color: str, size: int, dpr: float) -> QPixmap:
    renderer = QSvgRenderer(_svg_for(name, color))
    px = max(1, round(size * dpr))
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def icon(name: str, color: str | None = None, active: str | None = None,
         disabled: str | None = None) -> QIcon:
    from pdf_studio.theme import palette

    p = palette()
    normal = color or p.text
    on = active or p.accent
    off = disabled or p.faint
    dpr = 2.0
    ic = QIcon()
    for size in (16, 18, 20, 24, 32):
        ic.addPixmap(_pixmap(name, normal, size, dpr), QIcon.Normal, QIcon.Off)
        ic.addPixmap(_pixmap(name, on, size, dpr), QIcon.Normal, QIcon.On)
        ic.addPixmap(_pixmap(name, off, size, dpr), QIcon.Disabled, QIcon.Off)
        ic.addPixmap(_pixmap(name, off, size, dpr), QIcon.Disabled, QIcon.On)
    return ic


def pixmap(name: str, size: int = 18, color: str | None = None, dpr: float = 2.0) -> QPixmap:
    from pdf_studio.theme import palette

    return _pixmap(name, color or palette().text, size, dpr)


def clear_cache() -> None:
    _svg_for.cache_clear()
    _pixmap.cache_clear()


_MARK_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect width="64" height="64" rx="15" fill="{accent}"/>
<path d="M20 13h17.5L47 22.5V51H20z" fill="{paper}"/>
<path d="M37.5 13v9.5H47" fill="none" stroke="{accent}" stroke-width="2.6" stroke-linejoin="round"/>
<path d="M27 30h13M27 36h13M27 42h8" stroke="{accent}" stroke-width="2.4" stroke-linecap="round" opacity=".85"/>
<circle cx="45" cy="47" r="6.5" fill="{dot}"/>
</svg>"""


def app_icon() -> QIcon:
    """The designed PDF Studio application mark.

    The packaged source is a transparent PNG derived from ``logo.png`` by
    ``packaging/build_assets.py``. Keep the generated SVG fallback so a source
    checkout that has not run the asset build still opens with a usable icon.
    """
    brand_path = _BRAND_DIR / "app-icon.png"
    if brand_path.exists():
        source = QPixmap(str(brand_path))
        if not source.isNull():
            icon = QIcon()
            for size in (16, 24, 32, 48, 64, 128, 256, 512):
                icon.addPixmap(
                    source.scaled(
                        size,
                        size,
                        Qt.KeepAspectRatio,
                        Qt.SmoothTransformation,
                    )
                )
            return icon

    from pdf_studio.theme import palette

    p = palette()
    svg = _MARK_SVG.format(accent=p.accent, paper=p.chrome, dot=p.search_active)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    ic = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.Antialiasing, True)
        renderer.render(painter)
        painter.end()
        ic.addPixmap(pm)
    return ic


def logo_pixmap(size: int = 40) -> QPixmap:
    brand_path = _BRAND_DIR / "app-icon.png"
    if brand_path.exists():
        source = QPixmap(str(brand_path))
        if not source.isNull():
            dpr = 2.0
            pm = source.scaled(
                round(size * dpr),
                round(size * dpr),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
            pm.setDevicePixelRatio(dpr)
            return pm

    from pdf_studio.theme import palette

    p = palette()
    svg = _MARK_SVG.format(accent=p.accent, paper=p.chrome, dot=p.search_active)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    dpr = 2.0
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm
