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

"""Document session: modification tracking, undo, and application-level commands.

The UI never mutates a PDF directly. Every operation that can change the file goes
through this class, which snapshots for undo, marks the document modified, and
notifies views. Encoding-level work lives in the engine adapter.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from PySide6.QtCore import QObject, Signal

from pdf_studio.core.types import (
    AnnotationInfo,
    DocumentStats,
    FormFieldInfo,
    Metadata,
    OutlineItem,
    SearchMatch,
    TextPage,
    TextSpanInfo,
)
from pdf_studio.core.errors import PdfError, PdfOperationError
from pdf_studio.engines.pymupdf_engine import PdfEngineDocument


@dataclass
class _UndoEntry:
    label: str
    data: bytes
    token: int = 0


class DocumentSession(QObject):
    contentChanged = Signal(bool)   # structural=True means page count/order/size changed
    modifiedChanged = Signal(bool)
    saved = Signal(str)

    MAX_UNDO_ENTRIES = 12
    MAX_UNDO_BYTES = 192 * 1024 * 1024

    def __init__(
        self,
        path: str | Path = "Untitled.pdf",
        password: str | None = None,
        parent=None,
        *,
        data: bytes | None = None,
    ) -> None:
        super().__init__(parent)
        self._untitled = data is not None
        self._path = Path(path).expanduser().resolve() if data is None else Path(path)
        if data is not None:
            self._engine = PdfEngineDocument(data=data, password=password)
        else:
            self._engine = PdfEngineDocument(self._path, password=password)
        self._password = password
        self._modified = data is not None
        self._revision = 0
        self._undo: list[_UndoEntry] = []
        self._redo: list[_UndoEntry] = []
        self._page_sizes = self._engine.page_sizes
        # Logical state identity for undo/redo. Byte snapshots are not stable
        # between serializations, so dirty tracking uses history position.
        self._state_token = 0
        self._next_token = 1
        self._saved_token = -1 if data is not None else 0
        self._disk_signature = self._signature_for(self._path) if data is None else None

    # ------------------------------------------------------------------ basics
    @property
    def engine(self) -> PdfEngineDocument:
        return self._engine

    @property
    def path(self) -> Path:
        return self._path

    @property
    def display_name(self) -> str:
        return self._path.name

    @property
    def display_path(self) -> str:
        return str(self._path)

    @property
    def is_untitled(self) -> bool:
        return self._untitled or not self._path.is_absolute()

    @property
    def password(self) -> str | None:
        return self._password

    def set_password(self, password: str | None) -> None:
        """Remember the password used for subsequent encrypted saves.

        The caller is responsible for verifying the password against the file
        before calling this.
        """
        self._password = password or None

    @property
    def is_encrypted(self) -> bool:
        return self._engine.is_encrypted

    def security_info(self):
        """Return the document's cached encryption/permission description."""
        return self._engine.security_info()

    @staticmethod
    def _signature_for(path: Path) -> tuple[int, int] | None:
        try:
            stat = path.stat()
        except OSError:
            return None
        return (int(stat.st_mtime_ns), int(stat.st_size))

    @property
    def disk_signature(self) -> tuple[int, int] | None:
        return self._disk_signature

    def source_status(self) -> str:
        """Describe the on-disk source without changing session state.

        Returns ``untracked`` for untitled or in-memory documents, ``ok`` when
        the file still matches the last open/save, ``changed`` when another
        process replaced or edited it, and ``missing`` when it was removed.
        """
        if self._untitled or self._disk_signature is None:
            return "untracked"
        try:
            stat = self._path.stat()
        except FileNotFoundError:
            return "missing"
        except OSError:
            return "unknown"
        current = (int(stat.st_mtime_ns), int(stat.st_size))
        return "ok" if current == self._disk_signature else "changed"

    def refresh_disk_signature(self) -> None:
        if self._untitled:
            self._disk_signature = None
        else:
            self._disk_signature = self._signature_for(self._path)

    @property
    def page_count(self) -> int:
        return self._engine.page_count

    @property
    def page_sizes(self) -> list[tuple[float, float]]:
        return self._page_sizes

    @property
    def is_modified(self) -> bool:
        return self._modified

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_label(self) -> str:
        return self._undo[-1].label if self._undo else ""

    @property
    def redo_label(self) -> str:
        return self._redo[-1].label if self._redo else ""

    def page_size(self, page: int) -> tuple[float, float]:
        if 0 <= page < len(self._page_sizes):
            return self._page_sizes[page]
        return self._engine.page_size(page)

    def page_label(self, page: int) -> str:
        return self._engine.page_label(page)

    def page_rotation(self, page: int) -> int:
        return self._engine.page_rotation(page)

    def metadata(self) -> Metadata:
        return self._engine.metadata()

    def outline(self) -> list[OutlineItem]:
        return self._engine.outline()

    def annotations(self, page: int | None = None) -> list[AnnotationInfo]:
        return self._engine.annotations(page)

    def form_fields(self) -> list[FormFieldInfo]:
        return self._engine.form_fields()

    def add_form_field(
        self,
        page: int,
        rect: Sequence[float],
        *,
        name: str,
        label: str = "",
        field_type: str = "text",
        value: str = "",
        choices: Sequence[str] | None = None,
        required: bool = False,
        read_only: bool = False,
    ) -> FormFieldInfo:
        return self._engine.add_form_field(
            page=page,
            rect=rect,
            name=name,
            label=label,
            field_type=field_type,
            value=value,
            choices=choices,
            required=required,
            read_only=read_only,
        )

    def delete_form_field(self, page: int, name: str) -> bool:
        return self._engine.delete_form_field(page, name)

    def links(self, page: int):
        return self._engine.links(page)

    def text_page(self, page: int) -> TextPage:
        return self._engine.text_page(page)

    def stats(self) -> DocumentStats:
        return self._engine.stats()

    def search_page(self, page: int, needle: str) -> list[SearchMatch]:
        return self._engine.search_page(page, needle)

    def page_text(self, page: int) -> str:
        return self._engine.page_text(page)

    def attachments(self):
        return self._engine.attachments()

    def attachment_bytes(self, name: str) -> bytes:
        return self._engine.attachment_bytes(name)

    def snapshot_bytes(self) -> bytes:
        return self._engine.snapshot()

    def encrypted_snapshot(self) -> bytes:
        """Snapshot that keeps an encrypted document's protection dictionary."""
        return self._engine.encrypted_snapshot()

    def revision_bytes(self) -> tuple[bytes, int]:
        return self._engine.snapshot(), self._revision

    # ------------------------------------------------------------------- undo
    def _restore(self, data: bytes, token: int) -> None:
        was_modified = self._modified
        self._engine.close()
        self._engine = PdfEngineDocument(data=data, password=self._password)
        self._page_sizes = self._engine.page_sizes
        self._revision += 1
        self._state_token = token
        self._modified = token != self._saved_token
        self.contentChanged.emit(True)
        if self._modified != was_modified:
            self.modifiedChanged.emit(self._modified)

    def _push_undo(self, label: str, data: bytes | None) -> None:
        if not data:
            return
        if len(self._undo) >= self.MAX_UNDO_ENTRIES:
            self._undo.pop(0)
        self._undo.append(_UndoEntry(label, data, self._state_token))
        total = sum(len(e.data) for e in self._undo)
        while total > self.MAX_UNDO_BYTES and len(self._undo) > 1:
            total -= len(self._undo.pop(0).data)
        self._redo.clear()

    def _touch(self, structural: bool) -> None:
        self._state_token = self._next_token
        self._next_token += 1
        self._revision += 1
        if structural:
            self._page_sizes = self._engine.page_sizes
        changed = not self._modified
        self._modified = True
        if changed:
            self.modifiedChanged.emit(True)
        self.contentChanged.emit(structural)

    def _run(self, label: str, func: Callable, *, structural: bool = False):
        before = None
        try:
            before = self._engine.encrypted_snapshot()
        except PdfError:
            before = None
        try:
            result = func()
        except Exception:
            # Restore consistency if an engine operation half-completed.
            if before:
                try:
                    self._engine.close()
                    self._engine = PdfEngineDocument(data=before, password=self._password)
                    self._page_sizes = self._engine.page_sizes
                except Exception:
                    pass
            raise
        self._push_undo(label, before)
        self._touch(structural)
        return result

    def undo(self) -> str | None:
        if not self._undo:
            return None
        entry = self._undo.pop()
        current = self._engine.encrypted_snapshot()
        self._redo.append(_UndoEntry(entry.label, current, self._state_token))
        self._restore(entry.data, entry.token)
        return entry.label

    def redo(self) -> str | None:
        if not self._redo:
            return None
        entry = self._redo.pop()
        current = self._engine.encrypted_snapshot()
        self._undo.append(_UndoEntry(entry.label, current, self._state_token))
        self._restore(entry.data, entry.token)
        return entry.label

    # -------------------------------------------------------------- annotations
    def add_markup(
        self,
        page: int,
        quads: Sequence[Sequence[float]],
        kind: str,
        *,
        color: tuple[float, float, float] = (0.96, 0.75, 0.26),
        author: str = "You",
        content: str = "",
        opacity: float = 0.65,
    ) -> AnnotationInfo:
        return self._run(
            f"Add {kind}",
            lambda: self._engine.add_markup(
                page, quads, kind, color=color, author=author, content=content, opacity=opacity
            ),
        )

    def add_note(
        self,
        page: int,
        point: tuple[float, float],
        text: str,
        *,
        author: str = "You",
        color: tuple[float, float, float] = (0.98, 0.80, 0.28),
    ) -> AnnotationInfo:
        return self._run(
            "Add note", lambda: self._engine.add_note(page, point, text, author=author, color=color)
        )

    def add_freetext(
        self,
        page: int,
        rect: Sequence[float],
        text: str,
        *,
        author: str = "You",
        font_size: float = 12,
    ) -> AnnotationInfo:
        return self._run(
            "Add text box",
            lambda: self._engine.add_freetext(page, rect, text, author=author, font_size=font_size),
        )

    def add_rect(
        self,
        page: int,
        rect: Sequence[float],
        *,
        color: tuple[float, float, float] = (0.85, 0.33, 0.26),
        author: str = "You",
        content: str = "",
    ) -> AnnotationInfo:
        return self._run(
            "Add shape",
            lambda: self._engine.add_rect(page, rect, color=color, author=author, content=content),
        )

    def add_ink(
        self,
        page: int,
        strokes: Sequence[Sequence[tuple[float, float]]],
        *,
        color: tuple[float, float, float] = (0.84, 0.24, 0.20),
        author: str = "You",
    ) -> AnnotationInfo:
        return self._run(
            "Add ink", lambda: self._engine.add_ink(page, strokes, color=color, author=author)
        )

    def add_stamp(
        self,
        page: int,
        rect: Sequence[float],
        stamp: str = "Approved",
        *,
        author: str = "You",
    ) -> AnnotationInfo:
        return self._run(
            "Add stamp", lambda: self._engine.add_stamp(page, rect, stamp, author=author)
        )

    def place_image(
        self,
        page: int,
        rect: Sequence[float],
        *,
        stream: bytes | None = None,
        path: str | None = None,
    ) -> None:
        return self._run(
            "Place image", lambda: self._engine.place_image(page, rect, stream=stream, path=path)
        )

    def insert_text(
        self,
        page: int,
        point: tuple[float, float],
        text: str,
        *,
        font_size: float = 12,
        color: tuple[float, float, float] = (0.13, 0.12, 0.10),
    ) -> None:
        return self._run(
            "Add text",
            lambda: self._engine.insert_text(page, point, text, font_size=font_size, color=color),
        )

    def insert_textbox(
        self,
        page: int,
        rect: Sequence[float],
        text: str,
        *,
        font_size: float = 12,
        color: tuple[float, float, float] = (0.13, 0.12, 0.10),
        align: int = 0,
    ) -> None:
        return self._run(
            "Add text",
            lambda: self._engine.insert_textbox(
                page, rect, text, font_size=font_size, color=color, align=align
            ),
        )

    def update_annotation(
        self,
        page: int,
        xref: int,
        *,
        content: str | None = None,
        author: str | None = None,
        color: tuple[float, float, float] | None = None,
        opacity: float | None = None,
    ) -> AnnotationInfo:
        return self._run(
            "Update annotation",
            lambda: self._engine.update_annotation(
                page, xref, content=content, author=author, color=color, opacity=opacity
            ),
            structural=False,
        )

    def delete_annotation(self, page: int, xref: int) -> None:
        return self._run(
            "Delete annotation", lambda: self._engine.delete_annotation(page, xref)
        )

    def flatten_annotations(self) -> None:
        return self._run("Flatten annotations", self._engine.flatten_annotations)

    # -------------------------------------------------------------------- forms
    def set_form_value(self, page: int, name: str, value) -> FormFieldInfo | None:
        return self._run(
            "Fill form field", lambda: self._engine.set_form_value(page, name, value)
        )

    # ------------------------------------------------------------------- page ops
    def rotate_pages(self, pages: Sequence[int], delta: int) -> None:
        self._run("Rotate pages", lambda: self._engine.rotate_pages(pages, delta), structural=True)

    def delete_pages(self, pages: Sequence[int]) -> None:
        if len(pages) >= self.page_count:
            raise PdfOperationError("A document must keep at least one page.")
        self._run("Delete pages", lambda: self._engine.delete_pages(pages), structural=True)

    def move_page(self, source: int, target: int) -> None:
        self._run("Move page", lambda: self._engine.move_page(source, target), structural=True)

    def reorder_pages(self, order: Sequence[int]) -> None:
        self._run("Reorder pages", lambda: self._engine.reorder_pages(order), structural=True)

    def duplicate_page(self, page: int) -> None:
        self._run("Duplicate page", lambda: self._engine.duplicate_page(page), structural=True)

    def insert_blank_page(self, at: int) -> None:
        self._run("Insert blank page", lambda: self._engine.insert_blank_page(at), structural=True)

    def insert_pdf(self, at: int, path: str, password: str | None = None) -> None:
        self._run(
            "Insert PDF", lambda: self._engine.insert_pdf(at, path, password=password), structural=True
        )

    def extract_pages(self, pages: Sequence[int], output_path: str) -> None:
        self._engine.extract_pages(pages, output_path)

    def split(self, ranges: Sequence[tuple[int, int]], output_dir: str, prefix: str) -> list[str]:
        return self._engine.split(ranges, output_dir, prefix)

    def merge_bytes(self, at: int, data: bytes) -> None:
        self._run("Merge PDF", lambda: self._engine.merge(at, data), structural=True)

    # ------------------------------------------------------------------ security
    def replace_text(
        self,
        search: str,
        replacement: str,
        *,
        case_sensitive: bool = True,
        pages: Sequence[int] | None = None,
    ) -> int:
        before = None
        try:
            before = self._engine.encrypted_snapshot()
        except PdfError:
            before = None
        try:
            count = self._engine.replace_text(
                search,
                replacement,
                case_sensitive=case_sensitive,
                pages=pages,
            )
        except Exception:
            if before:
                try:
                    self._engine.close()
                    self._engine = PdfEngineDocument(data=before, password=self._password)
                    self._page_sizes = self._engine.page_sizes
                except Exception:
                    pass
            raise
        if count:
            self._push_undo("Replace text", before)
            self._touch(False)
        return count

    def text_span_at(self, page: int, x: float, y: float) -> TextSpanInfo | None:
        """Return the editable text span under a page-space point."""
        return self._engine.text_span_at(page, x, y)

    def replace_span(self, page: int, span: TextSpanInfo, replacement: str) -> bool:
        """Rewrite one text span in place, with the usual undo snapshot."""
        if replacement == span.text:
            return False
        before = None
        try:
            before = self._engine.encrypted_snapshot()
        except PdfError:
            before = None
        try:
            changed = self._engine.replace_span(page, span, replacement)
        except Exception:
            if before:
                try:
                    self._engine.close()
                    self._engine = PdfEngineDocument(data=before, password=self._password)
                    self._page_sizes = self._engine.page_sizes
                except Exception:
                    pass
            raise
        if changed:
            self._push_undo("Edit text", before)
            self._touch(False)
        return changed

    def redact(self, page: int, rects: Sequence[Sequence[float]]) -> None:
        self._run("Redact content", lambda: self._engine.redact(page, rects))

    def ocr_pages_needing_recognition(self) -> list[int]:
        """Pages that hold a scan with no searchable text layer."""
        try:
            from pdf_studio.services.ocr import detect_ocr_pages

            return detect_ocr_pages(self._engine)
        except Exception:
            return []

    def run_ocr(
        self,
        *,
        pages: Sequence[int] | None = None,
        language: str = "eng",
        dpi: int = 300,
        preference: str = "auto",
        force: bool = False,
        progress=None,
    ):
        """Recognise text in the open document and add it to this session.

        The recognised text becomes part of the document being edited, so it
        can be corrected with click-to-edit or find and replace straight away.
        The run goes through the normal command path, so it can be undone.
        """
        from pdf_studio.services.ocr import ocr_pages_in_place

        return self._run(
            "Recognise text",
            lambda: ocr_pages_in_place(
                self._engine,
                pages=pages,
                language=language,
                dpi=dpi,
                preference=preference,
                force=force,
                progress=progress,
            ),
        )

    def apply_ocr_recognition(self, recognition) -> int:
        """Insert text recognised from a snapshot into this session.

        Recognition happens on a background thread against an immutable copy;
        this step writes the result into the open document and runs on the UI
        thread. It uses the normal command path, so the run can be undone.
        """
        from pdf_studio.services.ocr import apply_recognition

        return self._run(
            "Recognise text",
            lambda: apply_recognition(self._engine, recognition),
        )

    def set_metadata(self, metadata: Metadata) -> None:
        self._run("Update metadata", lambda: self._engine.set_metadata(metadata))

    def clean_metadata(self) -> None:
        self._run("Clean metadata", self._engine.clean_metadata)

    def add_watermark(self, text: str, *, opacity: float = 0.18, diagonal: bool = True) -> None:
        self._run(
            "Add watermark",
            lambda: self._engine.add_watermark(text, opacity=opacity, diagonal=diagonal),
        )

    def add_page_numbers(self, *, position: str = "bottom", start: int = 1) -> None:
        self._run(
            "Add page numbers",
            lambda: self._engine.add_page_numbers(position=position, start=start),
        )

    def sanitize(self, *, remove_attachments: bool = True, remove_links: bool = True) -> None:
        self._run(
            "Sanitize document",
            lambda: self._engine.sanitize(remove_attachments=remove_attachments, remove_links=remove_links),
        )

    def add_attachment(self, path: str, name: str | None = None) -> None:
        self._run("Add attachment", lambda: self._engine.add_attachment(path, name))

    def remove_attachment(self, name: str) -> None:
        self._run("Remove attachment", lambda: self._engine.remove_attachment(name))

    # -------------------------------------------------------------------- saving
    def save_as(
        self,
        path: str | Path,
        *,
        user_password: str | None = None,
        owner_password: str | None = None,
        permissions: int = 4095,
        make_backup: bool = True,
        preserve_encryption: bool = True,
        encryption: str = "aes256",
    ) -> Path:
        target = Path(path).expanduser().resolve()
        if target.is_dir():
            raise PdfOperationError("Choose a file name, not a folder.")
        if target.exists() and make_backup:
            backup = target.with_name(target.name + ".bak")
            try:
                shutil.copy2(target, backup)
            except OSError as exc:
                raise PdfOperationError(f"Could not create a backup: {exc}") from exc

        if preserve_encryption and self._engine.is_encrypted and not user_password and not owner_password:
            # Keep the file's existing encryption dictionary (including owner
            # password and restrictions). The authenticated user password is
            # not an owner credential and must not replace it.
            keep_encryption = True
        else:
            keep_encryption = False

        try:
            self._engine.save_to(
                str(target),
                user_password=user_password,
                owner_password=owner_password,
                permissions=permissions,
                keep_encryption=keep_encryption,
                encryption=encryption,
            )
        except PdfError:
            raise
        self._path = target
        self._untitled = False
        self._disk_signature = self._signature_for(target)
        self._modified = False
        self._saved_token = self._state_token
        self.modifiedChanged.emit(False)
        self.saved.emit(str(target))
        return target

    def mark_saved_external(self, path: str | Path) -> None:
        self._path = Path(path).expanduser().resolve()
        self._disk_signature = self._signature_for(self._path)
        self._modified = False
        self._saved_token = self._state_token
        self.modifiedChanged.emit(False)
        self.saved.emit(str(self._path))

    def reload_from_disk(self) -> None:
        """Discard in-memory changes and reopen the source file.

        The replacement engine is opened before the current one is closed, so a
        missing, locked, or newly password-protected file leaves the session
        untouched and the error can be shown to the user.
        """
        if self.is_untitled:
            raise PdfOperationError("An untitled document cannot be reloaded from disk.")
        replacement = PdfEngineDocument(self._path, password=self._password)
        old = self._engine
        self._engine = replacement
        old.close()
        self._page_sizes = replacement.page_sizes
        self._undo.clear()
        self._redo.clear()
        self._revision += 1
        self._state_token = self._next_token
        self._next_token += 1
        self._saved_token = self._state_token
        self._modified = False
        self._disk_signature = self._signature_for(self._path)
        self.contentChanged.emit(True)
        self.modifiedChanged.emit(False)

    def close(self) -> None:
        self._engine.close()

    @staticmethod
    def open(path: str | Path, password: str | None = None, parent=None) -> "DocumentSession":
        return DocumentSession(path, password=password, parent=parent)

    @classmethod
    def recover(
        cls,
        data: bytes,
        *,
        source_path: str = "",
        display_name: str | None = None,
        password: str | None = None,
        parent=None,
        disk_signature: tuple[int, int] | None = None,
    ) -> "DocumentSession":
        """Build a modified session from a crash-recovery snapshot.

        A recovered session keeps the original file name and path so Save can
        return the work to its source, but it is always marked modified. The
        caller must still confirm any overwrite.
        """
        display = display_name or (
            Path(source_path).name if source_path else "Recovered document.pdf"
        )
        session = cls(display, password=password, parent=parent, data=data)
        if source_path:
            session._untitled = False
            session._path = Path(source_path).expanduser().resolve()
            session._disk_signature = disk_signature
        else:
            session._untitled = True
            session._path = Path(display)
            session._disk_signature = None
        session._modified = True
        session._saved_token = -1
        return session

