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

"""Formatting helpers shared by UI panels and dialogs."""

from __future__ import annotations

import re
from datetime import datetime


def human_size(size: int | float) -> str:
    try:
        value = float(size)
    except (TypeError, ValueError):
        return "—"
    if value < 1024:
        return f"{int(value)} B"
    units = ["KB", "MB", "GB", "TB"]
    value /= 1024
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if value < 10 else f"{value:.0f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def short_path(path: str, max_chars: int = 64) -> str:
    path = str(path)
    if len(path) <= max_chars:
        return path
    head = max_chars // 2 - 2
    tail = max_chars - head - 1
    return f"{path[:head]}…{path[-tail:]}"


def pdf_date(value: str) -> str:
    """Turn a PDF date string (D:YYYYMMDDHHmmSS...) into a readable date."""
    if not value:
        return ""
    raw = value
    if raw.startswith("D:"):
        raw = raw[2:]
    for fmt, length in (
        ("%Y%m%d%H%M%S", 14),
        ("%Y%m%d%H%M", 12),
        ("%Y%m%d", 8),
        ("%Y%m", 6),
        ("%Y", 4),
    ):
        try:
            return datetime.strptime(raw[:length], fmt).strftime("%d %b %Y, %H:%M")
        except ValueError:
            continue
    return value


def annotation_author(value: str) -> str:
    return value.strip() or "You"


def clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def despace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
