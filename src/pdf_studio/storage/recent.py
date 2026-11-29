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

"""SQLite-backed recent-file library.

Only file references and timestamps are stored. Document contents are never
copied into this database.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pdf_studio.core.paths import app_home


@dataclass(frozen=True)
class RecentFile:
    path: str
    name: str
    opened_at: float
    pinned: bool = False
    page_count: int = 0

    @property
    def parent(self) -> str:
        return str(Path(self.path).parent)

    @property
    def when(self) -> str:
        try:
            dt = datetime.fromtimestamp(self.opened_at, tz=timezone.utc).astimezone()
        except (ValueError, OSError):
            return ""
        now = datetime.now().astimezone()
        if dt.date() == now.date():
            return dt.strftime("Today, %H:%M")
        if (now.date() - dt.date()).days == 1:
            return dt.strftime("Yesterday, %H:%M")
        if dt.year == now.year:
            return dt.strftime("%d %b, %H:%M")
        return dt.strftime("%d %b %Y")


class RecentStore:
    def __init__(self, path: Path | None = None, limit: int = 12) -> None:
        self._path = path or (app_home() / "library.db")
        self.limit = max(1, int(limit))
        self._conn = sqlite3.connect(str(self._path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS recent (
                path TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                opened_at REAL NOT NULL,
                pinned INTEGER NOT NULL DEFAULT 0,
                page_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        self._conn.commit()

    def list(self, include_missing: bool = False) -> list[RecentFile]:
        rows = self._conn.execute(
            "SELECT * FROM recent ORDER BY pinned DESC, opened_at DESC LIMIT ?",
            (self.limit * 3,),
        ).fetchall()
        out: list[RecentFile] = []
        missing: list[str] = []
        for row in rows:
            if not include_missing and not Path(row["path"]).is_file():
                missing.append(row["path"])
                continue
            out.append(
                RecentFile(
                    path=row["path"],
                    name=row["name"],
                    opened_at=row["opened_at"],
                    pinned=bool(row["pinned"]),
                    page_count=row["page_count"],
                )
            )
            if len(out) >= self.limit:
                break
        if missing:
            self._conn.executemany("DELETE FROM recent WHERE path = ?", [(p,) for p in missing])
            self._conn.commit()
        return out

    def add(self, path: str, page_count: int = 0) -> None:
        resolved = str(Path(path).expanduser().resolve())
        name = Path(resolved).name
        now = datetime.now().timestamp()
        self._conn.execute(
            """
            INSERT INTO recent(path, name, opened_at, pinned, page_count)
            VALUES(?, ?, ?, 0, ?)
            ON CONFLICT(path) DO UPDATE SET
                name = excluded.name,
                opened_at = excluded.opened_at,
                page_count = excluded.page_count
            """,
            (resolved, name, now, page_count),
        )
        # Keep pinned entries, trim the rest.
        self._conn.execute(
            """
            DELETE FROM recent WHERE pinned = 0 AND path NOT IN (
                SELECT path FROM recent WHERE pinned = 0 ORDER BY opened_at DESC LIMIT ?
            )
            """,
            (self.limit,),
        )
        self._conn.commit()

    def remove(self, path: str) -> None:
        self._conn.execute("DELETE FROM recent WHERE path = ?", (path,))
        self._conn.commit()

    def clear(self) -> None:
        self._conn.execute("DELETE FROM recent WHERE pinned = 0")
        self._conn.commit()

    def toggle_pin(self, path: str) -> bool:
        row = self._conn.execute("SELECT pinned FROM recent WHERE path = ?", (path,)).fetchone()
        if row is None:
            return False
        pinned = 0 if row["pinned"] else 1
        self._conn.execute("UPDATE recent SET pinned = ? WHERE path = ?", (pinned, path))
        self._conn.commit()
        return bool(pinned)

    def close(self) -> None:
        self._conn.close()
