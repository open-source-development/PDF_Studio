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

"""Crash-recovery snapshots for unsaved documents.

Recovery copies are written beside the application's own data, never beside the
source PDF. Each entry is a JSON manifest plus a PDF snapshot. A manifest is
replaced atomically so a crash cannot leave a half-written entry.

The store deliberately keeps no passwords. Encrypted documents are snapshotted
with their existing encryption dictionary, so restoring one asks the user for
the password again.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from pdf_studio.core.paths import app_home

MANIFEST_VERSION = 1
DEFAULT_MAX_AGE_DAYS = 7


@dataclass(frozen=True)
class RecoveryEntry:
    key: str
    display_name: str
    source_path: str
    saved_at: float
    page_count: int
    encrypted: bool
    snapshot_path: Path
    size: int
    source_mtime_ns: int | None = None
    source_size: int | None = None

    @property
    def when(self) -> str:
        try:
            return time.strftime("%d %b %Y, %H:%M", time.localtime(self.saved_at))
        except (ValueError, OSError):
            return ""

    @property
    def source_label(self) -> str:
        if not self.source_path:
            return "Untitled document"
        return self.source_path


class RecoveryStore:
    """Small filesystem-backed store of unsaved document snapshots."""

    def __init__(self, directory: Path | None = None, *, max_age_days: int = DEFAULT_MAX_AGE_DAYS) -> None:
        self.directory = Path(directory) if directory else app_home() / "recovery"
        self.max_age_days = max(1, int(max_age_days))
        self._ensure_directory()

    # ------------------------------------------------------------------ paths
    def _ensure_directory(self) -> None:
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            if os.name != "nt":
                os.chmod(self.directory, 0o700)
        except OSError:
            # The caller reports the failure when it tries to write an entry.
            pass

    def _manifest_path(self, key: str) -> Path:
        return self.directory / f"{key}.json"

    def _snapshot_path(self, key: str) -> Path:
        return self.directory / f"{key}.pdf"

    @staticmethod
    def _safe_key(key: str) -> str:
        clean = "".join(ch for ch in str(key) if ch.isalnum() or ch in "-_")
        if not clean:
            raise ValueError("A recovery key is required.")
        return clean

    # ------------------------------------------------------------------ writes
    def save(
        self,
        key: str,
        data: bytes,
        *,
        display_name: str,
        source_path: str = "",
        page_count: int = 0,
        encrypted: bool = False,
        source_mtime_ns: int | None = None,
        source_size: int | None = None,
        now: float | None = None,
    ) -> RecoveryEntry:
        """Atomically write one recovery snapshot and its manifest."""
        key = self._safe_key(key)
        self._ensure_directory()
        timestamp = float(now if now is not None else time.time())
        snapshot = self.directory / f"{key}-{uuid4().hex}.pdf"
        manifest = self._manifest_path(key)

        snapshot_tmp: str | None = None
        manifest_tmp: str | None = None
        try:
            fd, snapshot_tmp = tempfile.mkstemp(
                prefix=f".{key}-", suffix=".pdf", dir=str(self.directory)
            )
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            if os.name != "nt":
                os.chmod(snapshot_tmp, 0o600)
            os.replace(snapshot_tmp, snapshot)
            snapshot_tmp = None

            payload = {
                "version": MANIFEST_VERSION,
                "key": key,
                "display_name": display_name,
                "source_path": source_path,
                "saved_at": timestamp,
                "page_count": int(page_count),
                "encrypted": bool(encrypted),
                "snapshot": snapshot.name,
                "size": len(data),
                "source_mtime_ns": source_mtime_ns,
                "source_size": source_size,
            }
            fd, manifest_tmp = tempfile.mkstemp(
                prefix=f".{key}-", suffix=".json", dir=str(self.directory)
            )
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            if os.name != "nt":
                os.chmod(manifest_tmp, 0o600)
            os.replace(manifest_tmp, manifest)
            manifest_tmp = None
            # The manifest now points at the new snapshot. Remove older
            # snapshots for this key without touching the live entry.
            for old in self.directory.glob(f"{key}-*.pdf"):
                if old != snapshot:
                    try:
                        old.unlink()
                    except OSError:
                        pass
            legacy = self._snapshot_path(key)
            if legacy.exists() and legacy != snapshot:
                try:
                    legacy.unlink()
                except OSError:
                    pass
        except Exception:
            for temporary in (snapshot_tmp, manifest_tmp):
                if temporary:
                    try:
                        os.unlink(temporary)
                    except OSError:
                        pass
            # The manifest was not replaced, so the new snapshot is unreachable.
            try:
                snapshot.unlink()
            except OSError:
                pass
            raise

        return RecoveryEntry(
            key=key,
            display_name=display_name,
            source_path=source_path,
            saved_at=timestamp,
            page_count=int(page_count),
            encrypted=bool(encrypted),
            snapshot_path=snapshot,
            size=len(data),
            source_mtime_ns=source_mtime_ns,
            source_size=source_size,
        )

    # ------------------------------------------------------------------- reads
    def list(self) -> list[RecoveryEntry]:
        """Return valid entries, newest first. Invalid entries are ignored."""
        entries: list[RecoveryEntry] = []
        cutoff = time.time() - self.max_age_days * 86400
        try:
            manifests = sorted(self.directory.glob("*.json"))
        except OSError:
            return entries
        for manifest in manifests:
            entry = self._read_manifest(manifest)
            if entry is None:
                continue
            if entry.saved_at < cutoff:
                self.remove(entry.key)
                continue
            entries.append(entry)
        entries.sort(key=lambda entry: entry.saved_at, reverse=True)
        return entries

    def _read_manifest(self, manifest: Path) -> RecoveryEntry | None:
        try:
            payload = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return None
        if not isinstance(payload, dict) or payload.get("version") != MANIFEST_VERSION:
            return None
        key = self._safe_key(str(payload.get("key") or manifest.stem))
        snapshot_name = str(payload.get("snapshot") or f"{key}.pdf")
        if Path(snapshot_name).name != snapshot_name:
            return None
        snapshot = self.directory / snapshot_name
        try:
            size = snapshot.stat().st_size
        except OSError:
            return None
        if size <= 0:
            return None
        mtime = payload.get("source_mtime_ns")
        source_size = payload.get("source_size")
        try:
            source_mtime_ns = int(mtime) if mtime is not None else None
        except (TypeError, ValueError):
            source_mtime_ns = None
        try:
            source_size = int(source_size) if source_size is not None else None
        except (TypeError, ValueError):
            source_size = None
        return RecoveryEntry(
            key=key,
            display_name=str(payload.get("display_name") or "Recovered document.pdf"),
            source_path=str(payload.get("source_path") or ""),
            saved_at=float(payload.get("saved_at") or 0),
            page_count=int(payload.get("page_count") or 0),
            encrypted=bool(payload.get("encrypted")),
            snapshot_path=snapshot,
            size=size,
            source_mtime_ns=source_mtime_ns,
            source_size=source_size,
        )

    def data(self, entry: RecoveryEntry) -> bytes:
        try:
            return entry.snapshot_path.read_bytes()
        except OSError as exc:
            raise OSError(f"Could not read the recovery copy: {exc}") from exc

    # ------------------------------------------------------------------ delete
    def remove(self, key: str) -> None:
        try:
            key = self._safe_key(key)
        except ValueError:
            return
        paths = [self._manifest_path(key), self._snapshot_path(key)]
        paths.extend(self.directory.glob(f"{key}-*.pdf"))
        for path in paths:
            try:
                path.unlink()
            except OSError:
                pass

    def clear(self) -> None:
        for entry in self.list():
            self.remove(entry.key)
