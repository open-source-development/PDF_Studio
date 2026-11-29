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

"""Small persisted settings layer built on QSettings (INI format)."""

from __future__ import annotations

from PySide6.QtCore import QSettings

from pdf_studio.core.paths import app_home


_DEFAULTS = {
    "appearance/theme": "light",
    "appearance/font_scale": 100,
    "reading/default_layout": "continuous",
    "reading/fit_mode": "width",
    "reading/remember_zoom": True,
    "ocr/engine": "auto",
    "files/recent_limit": 12,
    "files/keep_backup": True,
    "files/confirm_overwrite": True,
    "files/recovery_enabled": True,
    "files/check_external_changes": True,
    "privacy/remember_recent": True,
    "window/geometry": b"",
    "window/state": b"",
    "window/left_panel": True,
    "window/right_panel": True,
    "window/left_width": 280,
    "window/right_width": 292,
    "window/splitter_state": b"",
    "updates/check_on_start": False,
}


class Settings:
    def __init__(self) -> None:
        self._qs = QSettings(str(app_home() / "settings.ini"), QSettings.IniFormat)
        self._qs.setFallbacksEnabled(False)

    def get(self, key: str, default=None):
        fallback = _DEFAULTS.get(key, default)
        value = self._qs.value(key, fallback)
        if isinstance(fallback, bool):
            if isinstance(value, str):
                return value.lower() in ("1", "true", "yes", "on")
            return bool(value)
        if isinstance(fallback, int):
            try:
                return int(value)
            except (TypeError, ValueError):
                return fallback
        return value

    def set(self, key: str, value) -> None:
        self._qs.setValue(key, value)

    def sync(self) -> None:
        self._qs.sync()

    @property
    def theme(self) -> str:
        value = str(self.get("appearance/theme", "light"))
        return value if value in ("light", "dark") else "light"

    @theme.setter
    def theme(self, value: str) -> None:
        self.set("appearance/theme", "dark" if value == "dark" else "light")
