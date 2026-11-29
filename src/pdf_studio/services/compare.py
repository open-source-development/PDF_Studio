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

"""Page-by-page document comparison.

The service compares extracted text and a rendered preview of every page. It
runs from immutable byte snapshots, so it can safely execute on a worker thread
without touching an open editing session.

PyMuPDF is imported lazily. The UI only consumes the plain dataclasses in this
module; it never handles a document object.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from dataclasses import dataclass

from pdf_studio.core.errors import PdfError

DEFAULT_MAX_PAGES = 250
_MAX_DISPLAY_TOKENS = 30_000
_TOKEN_RE = re.compile(r"\S+\s*")


@dataclass(frozen=True)
class PageComparison:
    """One page in a comparison result.

    ``status`` is one of ``same``, ``changed``, ``left_only`` or ``right_only``.
    Text segments are ``(kind, text)`` pairs where kind is ``same``, ``ins`` or
    ``del``. Preview bytes are JPEG images for changed and single-sided pages.
    """

    page: int
    status: str
    detail: str
    left_segments: tuple[tuple[str, str], ...] = ()
    right_segments: tuple[tuple[str, str], ...] = ()
    left_preview: bytes | None = None
    right_preview: bytes | None = None
    added_words: int = 0
    removed_words: int = 0
    text_changed: bool = False
    visual_changed: bool = False

    @property
    def key(self) -> str:
        return f"page-{self.page}"

    @property
    def is_different(self) -> bool:
        return self.status != "same"


@dataclass(frozen=True)
class ComparisonResult:
    left_pages: int
    right_pages: int
    pages: tuple[PageComparison, ...]
    max_pages: int = DEFAULT_MAX_PAGES
    truncated: bool = False

    @property
    def changed_count(self) -> int:
        return sum(1 for page in self.pages if page.status == "changed")

    @property
    def added_count(self) -> int:
        return sum(1 for page in self.pages if page.status == "right_only")

    @property
    def removed_count(self) -> int:
        return sum(1 for page in self.pages if page.status == "left_only")

    @property
    def unchanged_count(self) -> int:
        return sum(1 for page in self.pages if page.status == "same")

    @property
    def difference_count(self) -> int:
        return sum(1 for page in self.pages if page.status != "same")

    @property
    def comparable_pages(self) -> int:
        return len(self.pages)

    @property
    def identical(self) -> bool:
        return (
            not self.truncated
            and self.left_pages == self.right_pages
            and self.difference_count == 0
        )


def _open_document(data: bytes, label: str):
    try:
        import pymupdf as fitz
    except Exception as exc:  # pragma: no cover - packaging failure
        raise PdfError(f"The PDF engine is unavailable: {exc}") from exc

    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - normalise engine errors
        raise PdfError(f"Could not open the {label} document: {exc}") from exc
    if document.needs_pass:
        document.close()
        raise PdfError(f"The {label} document is password-protected and cannot be compared.")
    if document.page_count == 0:
        document.close()
        raise PdfError(f"The {label} document has no pages.")
    return document


def _tokens(text: str) -> list[str]:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Keep trailing whitespace in each token so the reconstructed view stays
    # readable, but compare only the visible token itself.
    return _TOKEN_RE.findall(text)


def _append(segments: list[tuple[str, str]], kind: str, text: str) -> None:
    if not text:
        return
    if segments and segments[-1][0] == kind:
        previous_kind, previous_text = segments[-1]
        segments[-1] = (previous_kind, previous_text + text)
    else:
        segments.append((kind, text))


def _count_words(segments: list[tuple[str, str]], kind: str) -> int:
    return sum(1 for segment_kind, text in segments if segment_kind == kind and text.strip())


def _diff_text(left: str, right: str) -> tuple[
    tuple[tuple[str, str], ...],
    tuple[tuple[str, str], ...],
    int,
    int,
]:
    left_tokens = _tokens(left)
    right_tokens = _tokens(right)
    left_normal = [token.strip() for token in left_tokens]
    right_normal = [token.strip() for token in right_tokens]
    if left_normal == right_normal:
        left_segments = (("same", left),) if left else ()
        right_segments = (("same", right),) if right else ()
        return left_segments, right_segments, 0, 0

    matcher = difflib.SequenceMatcher(
        None,
        left_normal,
        right_normal,
        autojunk=len(left_normal) + len(right_normal) > 20_000,
    )
    left_segments: list[tuple[str, str]] = []
    right_segments: list[tuple[str, str]] = []
    for opcode, left_start, left_end, right_start, right_end in matcher.get_opcodes():
        if opcode == "equal":
            _append(left_segments, "same", "".join(left_tokens[left_start:left_end]))
            _append(right_segments, "same", "".join(right_tokens[right_start:right_end]))
        elif opcode == "delete":
            _append(left_segments, "del", "".join(left_tokens[left_start:left_end]))
        elif opcode == "insert":
            _append(right_segments, "ins", "".join(right_tokens[right_start:right_end]))
        else:  # replace
            _append(left_segments, "del", "".join(left_tokens[left_start:left_end]))
            _append(right_segments, "ins", "".join(right_tokens[right_start:right_end]))

    return (
        tuple(left_segments),
        tuple(right_segments),
        _count_words(right_segments, "ins"),
        _count_words(left_segments, "del"),
    )


def _cap_segments(
    segments: tuple[tuple[str, str], ...],
) -> tuple[tuple[str, str], ...]:
    """Keep huge pages from building multi-megabyte rich-text documents."""

    kept: list[tuple[str, str]] = []
    remaining = _MAX_DISPLAY_TOKENS
    for kind, text in segments:
        pieces = text.splitlines(keepends=True)
        if len(pieces) > remaining:
            kept.append((kind, "".join(pieces[:remaining])))
            kept.append(("same", "\n\n[Text preview truncated for performance.]"))
            break
        kept.append((kind, text))
        remaining -= len(pieces)
        if remaining <= 0:
            kept.append(("same", "\n\n[Text preview truncated for performance.]"))
            break
    return tuple(kept)


def _page_text(page) -> str:
    try:
        return page.get_text("text")
    except Exception:
        return ""


def _preview(page) -> tuple[bytes | None, bytes | None]:
    """Return (visual digest, JPEG preview) for a page."""

    try:
        import pymupdf as fitz

        rect = page.rect
        zoom = min(0.85, 900.0 / max(1.0, rect.width, rect.height))
        pixmap = page.get_pixmap(
            matrix=fitz.Matrix(zoom, zoom),
            colorspace=fitz.csRGB,
            alpha=False,
            annots=True,
        )
        digest = hashlib.sha1(bytes(pixmap.samples)).digest()
        preview = pixmap.tobytes("jpeg", jpg_quality=82)
        return digest, preview
    except Exception:
        return None, None


def _detail(
    *,
    text_changed: bool,
    visual_changed: bool,
    added: int,
    removed: int,
) -> str:
    if not text_changed and not visual_changed:
        return "No visible changes"
    if not text_changed and visual_changed:
        return "Visual changes only"
    parts: list[str] = []
    if added:
        parts.append(f"{added} word{'s' if added != 1 else ''} added")
    if removed:
        parts.append(f"{removed} word{'s' if removed != 1 else ''} removed")
    if not parts:
        parts.append("Text layer changed")
    if visual_changed:
        parts.append("layout also changed")
    return "; ".join(parts).capitalize()


def compare_documents(
    left_data: bytes,
    right_data: bytes,
    *,
    progress=None,
    max_pages: int = DEFAULT_MAX_PAGES,
) -> ComparisonResult:
    """Compare two PDF byte snapshots.

    ``left`` is the original/current document and ``right`` is the document it
    is compared against. At most ``max_pages`` pages are inspected from each
    file; page counts in the result always describe the full documents.
    """

    if not left_data or not right_data:
        raise PdfError("Both documents need content before they can be compared.")
    limit = max(1, int(max_pages))
    left_document = _open_document(left_data, "first")
    try:
        right_document = _open_document(right_data, "second")
    except Exception:
        left_document.close()
        raise

    left_pages = int(left_document.page_count)
    right_pages = int(right_document.page_count)
    total_pages = max(left_pages, right_pages)
    compared_pages = min(total_pages, limit)
    pages: list[PageComparison] = []

    try:
        for index in range(compared_pages):
            left_page = left_document[index] if index < left_pages else None
            right_page = right_document[index] if index < right_pages else None
            left_text = _page_text(left_page) if left_page is not None else ""
            right_text = _page_text(right_page) if right_page is not None else ""

            if left_page is None:
                snippet = _diff_text("", right_text)[1]
                _digest, preview = _preview(right_page)
                pages.append(
                    PageComparison(
                        page=index,
                        status="right_only",
                        detail="Page exists only in the second document",
                        right_segments=_cap_segments(snippet),
                        right_preview=preview,
                        added_words=len(right_text.split()),
                        text_changed=True,
                        visual_changed=True,
                    )
                )
            elif right_page is None:
                snippet = _diff_text(left_text, "")[0]
                _digest, preview = _preview(left_page)
                pages.append(
                    PageComparison(
                        page=index,
                        status="left_only",
                        detail="Page exists only in the first document",
                        left_segments=_cap_segments(snippet),
                        left_preview=preview,
                        removed_words=len(left_text.split()),
                        text_changed=True,
                        visual_changed=True,
                    )
                )
            else:
                left_digest, left_preview = _preview(left_page)
                right_digest, right_preview = _preview(right_page)

                if left_digest is not None and right_digest is not None:
                    visual_changed = left_digest != right_digest
                else:
                    visual_changed = left_text != right_text

                if left_text == right_text:
                    text_changed = False
                    left_segments = (("same", left_text),) if left_text else ()
                    right_segments = (("same", right_text),) if right_text else ()
                    added = removed = 0
                else:
                    text_changed = True
                    left_segments, right_segments, added, removed = _diff_text(
                        left_text, right_text
                    )
                    left_segments = _cap_segments(left_segments)
                    right_segments = _cap_segments(right_segments)

                changed = text_changed or visual_changed
                pages.append(
                    PageComparison(
                        page=index,
                        status="changed" if changed else "same",
                        detail=_detail(
                            text_changed=text_changed,
                            visual_changed=visual_changed,
                            added=added,
                            removed=removed,
                        ),
                        left_segments=left_segments,
                        right_segments=right_segments,
                        left_preview=left_preview if changed else None,
                        right_preview=right_preview if changed else None,
                        added_words=added,
                        removed_words=removed,
                        text_changed=text_changed,
                        visual_changed=visual_changed,
                    )
                )

            if progress is not None:
                progress("Comparing pages", index + 1, compared_pages)
    except PdfError:
        raise
    except Exception as exc:  # noqa: BLE001 - report a clean message to the UI
        raise PdfError(f"Could not compare the documents: {exc}") from exc
    finally:
        left_document.close()
        right_document.close()

    return ComparisonResult(
        left_pages=left_pages,
        right_pages=right_pages,
        pages=tuple(pages),
        max_pages=limit,
        truncated=total_pages > compared_pages,
    )


__all__ = [
    "ComparisonResult",
    "DEFAULT_MAX_PAGES",
    "PageComparison",
    "compare_documents",
]
