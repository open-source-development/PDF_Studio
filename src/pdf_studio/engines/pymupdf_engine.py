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

"""PyMuPDF engine adapter.

This is the only module in the application that imports the PDF engine. The UI
and domain layers talk in the plain types from ``pdf_studio.core.types``.

Licensing: PyMuPDF is AGPL-3.0 or commercially licensed. PDF Studio uses the
AGPL-3.0 option and is therefore itself released under AGPL-3.0; see
docs/LICENSING.md and NOTICE. The adapter boundary exists so the engine can be
replaced (for example with PDFium + pypdf) without rewriting the UI.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Iterable, Sequence

import pymupdf as fitz

from pdf_studio.core.types import (
    ANNOTATION_TYPE_NAMES,
    AnnotationInfo,
    AttachmentInfo,
    DocumentStats,
    FormFieldInfo,
    LinkInfo,
    Metadata,
    OcrLine,
    OcrRegion,
    OutlineItem,
    PageImageInfo,
    PdfSecurityInfo,
    RenderedPage,
    SearchMatch,
    TextChar,
    TextPage,
    TextSpanInfo,
)

PDF_OPEN_ERRORS = (RuntimeError, ValueError, OSError, fitz.FileDataError)

ENCRYPTION_METHODS = {
    "aes256": fitz.PDF_ENCRYPT_AES_256,
    "aes-256": fitz.PDF_ENCRYPT_AES_256,
    "aes128": fitz.PDF_ENCRYPT_AES_128,
    "aes-128": fitz.PDF_ENCRYPT_AES_128,
    "rc4-128": fitz.PDF_ENCRYPT_RC4_128,
    "rc4": fitz.PDF_ENCRYPT_RC4_128,
    "rc4-40": fitz.PDF_ENCRYPT_RC4_40,
}


def encryption_constant(method: str | int | None) -> int:
    """Map a user-facing encryption name to PyMuPDF's constant."""
    if isinstance(method, int):
        return method
    return ENCRYPTION_METHODS.get(str(method or "aes256").lower(), fitz.PDF_ENCRYPT_AES_256)


from pdf_studio.core.errors import (  # re-exported for adapter callers
    PdfCorrupt,
    PdfError,
    PdfOperationError,
    PdfPasswordRequired,
)


STAMP_NAMES = {
    "Approved": 0,
    "As Is": 1,
    "Confidential": 2,
    "Departmental": 3,
    "Draft": 4,
    "Experimental": 5,
    "Expired": 6,
    "Final": 7,
    "For Comment": 8,
    "For Public Release": 9,
    "Not Approved": 10,
    "Not For Public Release": 11,
    "Sold": 12,
    "Top Secret": 13,
}


def _rect_tuple(r) -> tuple[float, float, float, float]:
    return (float(r.x0), float(r.y0), float(r.x1), float(r.y1))


def _color_tuple(value) -> tuple[float, float, float] | None:
    if not value:
        return None
    try:
        if len(value) >= 3:
            return (float(value[0]), float(value[1]), float(value[2]))
    except (TypeError, ValueError):
        return None
    return None


def _rgb_from_int(value) -> tuple[float, float, float]:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return (0.13, 0.12, 0.10)
    return (
        ((number >> 16) & 0xFF) / 255.0,
        ((number >> 8) & 0xFF) / 255.0,
        (number & 0xFF) / 255.0,
    )


def _builtin_font_for_span(span: dict) -> str:
    name = str(span.get("font", "")).lower()
    flags = int(span.get("flags", 0) or 0)
    bold = "bold" in name or bool(flags & 16)
    italic = "italic" in name or "oblique" in name or bool(flags & 2)
    mono = "courier" in name or "mono" in name or bool(flags & 8)
    serif = "times" in name or "serif" in name or bool(flags & 4)
    if mono:
        return "cobi" if bold and italic else "coit" if italic else "cobo" if bold else "cour"
    if serif:
        return "tibi" if bold and italic else "tiit" if italic else "tibo" if bold else "tiro"
    return "hebi" if bold and italic else "heit" if italic else "hebo" if bold else "helv"


def _block_sort_key(block: dict) -> tuple[float, float]:
    """Sort key that groups blocks into reading order.

    The vertical position is rounded so blocks that sit on the same line are
    ordered left to right rather than by a fraction of a point.
    """
    bbox = block.get("bbox") or (0.0, 0.0, 0.0, 0.0)
    try:
        x0 = float(bbox[0])
        y0 = float(bbox[1])
    except (TypeError, ValueError, IndexError):
        x0 = 0.0
        y0 = 0.0
    return round(y0, 1), x0


def _reading_order_blocks(page) -> list[dict]:
    """Return a page's text blocks in reading order.

    A text layer that was added by OCR, or rewritten by an in-place edit, is
    written into a later content stream, so the raw stream order would place
    it at the end of the page instead of where it is printed. PyMuPDF's own
    ``sort=True`` option fixes that but merges neighbouring blocks, which
    splits rotated text such as a diagonal watermark. Sorting whole blocks
    here keeps every block intact and still gives the expected order.
    """
    blocks: list[dict] = []
    try:
        raw = page.get_text("dict")
    except Exception:
        return blocks
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        if block.get("lines"):
            blocks.append(block)
    blocks.sort(key=_block_sort_key)
    return blocks


def _block_text(block: dict) -> list[str]:
    """Return the text lines of one block."""
    lines: list[str] = []
    for line in block.get("lines", []):
        text = "".join(str(span.get("text", "")) for span in line.get("spans", []))
        if text:
            lines.append(text)
    return lines


def _sample_ink_color(page, rect: "fitz.Rect") -> tuple[float, float, float] | None:
    """Estimate the colour of the ink in a scanned text region.

    Glyph pixels are the darkest part of the region, so the colour of the
    darkest frequent pixels is the colour the text was printed in. Matching it
    keeps a corrected word looking like it belongs to the same scan.
    """
    try:
        target = fitz.Rect(rect)
        if target.is_empty:
            return None
        clip = target & page.rect
        if clip.is_empty:
            return None
        pix = page.get_pixmap(
            matrix=fitz.Matrix(2, 2), clip=clip, alpha=False, colorspace=fitz.csRGB
        )
        samples = pix.samples
        if not samples:
            return None
        counts: dict[tuple[int, int, int], int] = {}
        total = 0
        step = max(1, pix.n)
        for index in range(0, len(samples) - 2, step):
            key = (samples[index], samples[index + 1], samples[index + 2])
            counts[key] = counts.get(key, 0) + 1
            total += 1
        if not counts:
            return None

        def luminance(key: tuple[int, int, int]) -> float:
            return 0.2126 * key[0] + 0.7152 * key[1] + 0.0722 * key[2]

        ordered = sorted(counts.items(), key=lambda item: luminance(item[0]))
        cut = max(1, int(len(ordered) * 0.1))
        band = ordered[:cut]
        best = max(band, key=lambda item: item[1])[0]
        if luminance(best) > 140:
            return None
        return best[0] / 255.0, best[1] / 255.0, best[2] / 255.0
    except Exception:
        return None


def _estimate_bold(page, rect: "fitz.Rect") -> bool:
    """Guess whether scanned text is bold from its ink coverage.

    Bold strokes cover noticeably more of the glyph box than regular ones.
    The threshold is deliberately conservative so ordinary body text is not
    mistaken for a heading.
    """
    try:
        target = fitz.Rect(rect)
        if target.is_empty:
            return False
        clip = target & page.rect
        if clip.is_empty:
            return False
        pix = page.get_pixmap(
            matrix=fitz.Matrix(2, 2), clip=clip, alpha=False, colorspace=fitz.csRGB
        )
        samples = pix.samples
        if not samples:
            return False
        dark = 0
        total = 0
        step = max(1, pix.n)
        for index in range(0, len(samples) - 2, step):
            luminance = (
                0.2126 * samples[index]
                + 0.7152 * samples[index + 1]
                + 0.0722 * samples[index + 2]
            )
            if luminance < 140:
                dark += 1
            total += 1
        if not total:
            return False
        return dark / total >= 0.3
    except Exception:
        return False


def _draw_text_in_rect(
    page,
    rect: "fitz.Rect",
    origin: tuple[float, float],
    text: str,
    size: float,
    font: str,
    color: tuple[float, float, float],
) -> None:
    """Draw replacement text at the original baseline, fitted to the span width."""
    if not text:
        return
    new_size = max(4.0, float(size or 12.0))
    natural = fitz.get_text_length(text, fontname=font, fontsize=new_size)
    scale = 1.0
    if rect.width > 0 and natural > rect.width:
        scale = rect.width / natural
        if scale < 0.55:
            new_size = max(4.0, new_size * scale)
            natural = fitz.get_text_length(text, fontname=font, fontsize=new_size)
            scale = max(0.55, rect.width / natural) if natural > rect.width else 1.0
    morph = None
    if scale < 0.999:
        morph = (fitz.Point(origin), fitz.Matrix(scale, 1))
    page.insert_text(
        origin,
        text,
        fontsize=new_size,
        fontname=font,
        color=color,
        morph=morph,
        overlay=True,
    )


# Base-14 and near-identical font names that an OCR text layer is usually
# written with. A span in one of these on a raster-dominated page is a strong
# sign that the text was recognised rather than born digital.
_OCR_BASE_FONTS = frozenset(
    {
        "cobi",
        "cobo",
        "coit",
        "cour",
        "hebi",
        "hebo",
        "heit",
        "helv",
        "tibi",
        "tibo",
        "tiit",
        "tiro",
        "zadb",
        "symbol",
    }
)

# Fraction of a page that raster images must cover before it is a scan.
_SCANNED_COVERAGE = 0.55


def _is_base_ocr_font(font_name: str) -> bool:
    """True when a reported span font is one of the plain base-14 fonts."""
    name = (font_name or "").strip().lower()
    if not name:
        return False
    if name in _OCR_BASE_FONTS:
        return True
    for known in _OCR_BASE_FONTS:
        if name.startswith(known):
            return True
    return name.startswith("arial") or name.startswith("helvetica")


def _image_coverage(page) -> float:
    """Fraction of the page area covered by raster images."""
    try:
        page_area = abs(page.rect.get_area())
        if page_area <= 0:
            return 0.0
        covered = 0.0
        for info in page.get_image_info():
            bbox = info.get("bbox")
            if bbox:
                try:
                    rect = fitz.Rect(bbox) & page.rect
                except (TypeError, ValueError):
                    continue
                if rect.is_empty or rect.is_infinite:
                    continue
                covered += abs(rect.get_area())
    except Exception:
        return 0.0
    return min(1.0, covered / page_area)


def _sample_background_color(page, rect: "fitz.Rect") -> tuple[float, float, float]:
    """Estimate the paper colour behind a region so an edit can cover the scan.

    The most common colour in the region is the background, because glyphs
    cover only a minority of the area. When the page has a dark background the
    brightest frequent colour is used instead, so the patch blends in.
    """
    fallback = (1.0, 1.0, 1.0)
    try:
        target = fitz.Rect(rect)
        if target.is_empty:
            return fallback
        band = fitz.Rect(
            target.x0,
            target.y0 - target.height * 0.35,
            target.x1,
            target.y0 - 0.5,
        )
        if band.is_empty or band.height <= 0:
            band = target
        clip = band & page.rect
        if clip.is_empty:
            return fallback
        pix = page.get_pixmap(
            matrix=fitz.Matrix(2, 2), clip=clip, alpha=False, colorspace=fitz.csRGB
        )
        samples = pix.samples
        if not samples:
            return fallback
        counts: dict[tuple[int, int, int], int] = {}
        total = 0
        step = max(1, pix.n)
        for index in range(0, len(samples) - 2, step):
            key = (samples[index], samples[index + 1], samples[index + 2])
            counts[key] = counts.get(key, 0) + 1
            total += 1
        if not counts:
            return fallback
        ranked = sorted(counts.items(), key=lambda item: item[1], reverse=True)
        threshold = max(1, int(total * 0.04))
    except Exception:
        return fallback
    try:
        candidates = [key for key, count in ranked if count >= threshold]
        if not candidates:
            candidates = [ranked[0][0]]

        def luminance(key: tuple[int, int, int]) -> float:
            return 0.2126 * key[0] + 0.7152 * key[1] + 0.0722 * key[2]

        best = max(candidates, key=luminance)
        return best[0] / 255.0, best[1] / 255.0, best[2] / 255.0
    except Exception:
        return fallback


class PdfEngineDocument:
    def __init__(
        self,
        path: str | os.PathLike | None = None,
        *,
        data: bytes | None = None,
        password: str | None = None,
        filetype: str = "pdf",
    ) -> None:
        self._path = str(path) if path else None
        self._password = password
        self._from_bytes = data is not None
        if path is None and data is None:
            raise ValueError("path or data is required")
        try:
            if path is not None:
                self._doc = fitz.open(str(path))
            else:
                self._doc = fitz.open(stream=data, filetype=filetype)
        except Exception as exc:  # noqa: BLE001 - engine errors are normalised here
            raise PdfCorrupt(f"Could not open the document: {exc}") from exc

        # PyMuPDF 1.28 invalidates the encryption key used by
        # ``tobytes(PDF_ENCRYPT_KEEP)`` when ``needs_pass`` is read after
        # authentication. Cache both flags while the document is still in its
        # initial state and never query the live properties again.
        self._needs_pass = bool(self._doc.needs_pass)
        self._encrypted = bool(self._doc.is_encrypted or self._needs_pass)
        if self._needs_pass:
            if not password:
                self._doc.close()
                raise PdfPasswordRequired()
            if not self._doc.authenticate(password):
                self._doc.close()
                raise PdfPasswordRequired("The password is incorrect.", incorrect=True)
            self._password = password

        # A permission-only PDF (empty user password, restricted owner
        # permissions) reports needs_pass=False and is_encrypted=False even
        # though its encryption dictionary is present. Read the dictionary
        # description once, after authentication, and cache it so the UI and
        # save path do not silently drop those restrictions.
        try:
            cached_metadata = self._doc.metadata or {}
        except Exception:
            cached_metadata = {}
        self._encryption = str(cached_metadata.get("encryption") or "")
        try:
            self._permissions = int(self._doc.permissions)
        except Exception:
            self._permissions = -1
        self._encrypted = bool(self._encrypted or self._encryption)

        if self._doc.page_count == 0:
            self._doc.close()
            raise PdfCorrupt("The document has no pages.")

        # Region of every OCR line added in this session, keyed by page. It
        # lets a later text edit correct the visible scan instead of only the
        # invisible text layer.
        self._ocr_regions: dict[int, list[OcrRegion]] = {}

        # One cached page object per index, so an annotation reference stays
        # valid after the page object is handed out.
        self._pages_cache: dict[int, object] = {}

        # Strong references to the annotations currently held by the UI,
        # together with the page that owns them. PyMuPDF binds an annotation
        # to a weak reference to its page, so both have to stay alive.
        self._annot_refs: dict[int, tuple[object, object]] = {}

    # ------------------------------------------------------------------ basics
    def close(self) -> None:
        try:
            self._doc.close()
        except Exception:
            pass

    @property
    def path(self) -> str | None:
        return self._path

    @property
    def password(self) -> str | None:
        return self._password

    @property
    def page_count(self) -> int:
        return self._doc.page_count

    @property
    def is_encrypted(self) -> bool:
        # Cached at open time. Querying ``Document.needs_pass`` after an
        # authenticated open corrupts PyMuPDF's PDF_ENCRYPT_KEEP output.
        return self._encrypted

    @property
    def encryption(self) -> str:
        """Cached encryption dictionary description, e.g. "Standard V5 R6 256-bit AES"."""
        return self._encryption

    @property
    def permissions(self) -> int:
        return self._permissions

    def security_info(self) -> PdfSecurityInfo:
        return PdfSecurityInfo(
            encrypted=self._encrypted,
            password_required=self._needs_pass,
            encryption=self._encryption,
            permissions=self._permissions,
        )

    @property
    def page_sizes(self) -> list[tuple[float, float]]:
        out = []
        for page in self._doc:
            r = page.rect
            out.append((float(r.width), float(r.height)))
        return out

    def page_size(self, page: int) -> tuple[float, float]:
        r = self._doc[page].rect
        return (float(r.width), float(r.height))

    def page_rotation(self, page: int) -> int:
        return int(self._doc[page].rotation)

    def page_label(self, page: int) -> str:
        try:
            label = self._doc[page].get_label()
            return label or str(page + 1)
        except Exception:
            return str(page + 1)

    def snapshot(self) -> bytes:
        """Return a decrypted in-memory copy for views and content services.

        ``Document.tobytes`` defaults to unencrypted output. Writing that from
        the live document would also drop MuPDF's encryption state, so later
        ``PDF_ENCRYPT_KEEP`` saves would silently produce an unencrypted file.
        For encrypted documents, take an encrypted snapshot first and decrypt a
        throwaway copy, leaving the live document's encryption intact.
        """
        try:
            if self.is_encrypted:
                with fitz.open(
                    stream=self._doc.tobytes(
                        garbage=0,
                        deflate=False,
                        encryption=fitz.PDF_ENCRYPT_KEEP,
                    ),
                    filetype="pdf",
                ) as copy:
                    if copy.needs_pass and not copy.authenticate(self._password or ""):
                        raise PdfOperationError("Could not decrypt the document snapshot.")
                    return copy.tobytes(
                        garbage=0,
                        deflate=False,
                        encryption=fitz.PDF_ENCRYPT_NONE,
                    )
            return self._doc.tobytes(garbage=0, deflate=False)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not snapshot the document: {exc}") from exc

    def encrypted_snapshot(self) -> bytes:
        """Return a snapshot that retains the document's encryption.

        Used for history entries so undo/redo restores of an authenticated
        document can keep the original owner password and permissions.
        """
        try:
            if self.is_encrypted:
                return self._doc.tobytes(
                    garbage=0,
                    deflate=False,
                    encryption=fitz.PDF_ENCRYPT_KEEP,
                )
            return self._doc.tobytes(garbage=0, deflate=False)
        except Exception as exc:
            raise PdfOperationError(f"Could not snapshot the document: {exc}") from exc

    def file_size(self) -> int:
        if self._path:
            try:
                return os.path.getsize(self._path)
            except OSError:
                pass
        try:
            return len(self.snapshot())
        except PdfError:
            return 0

    def pdf_version(self) -> str:
        return str(self._doc.metadata.get("format") or "PDF")

    # ------------------------------------------------------------------ render
    def render_page(
        self,
        page: int,
        zoom: float,
        *,
        dpr: float = 1.0,
        annots: bool = True,
        alpha: bool = False,
    ) -> RenderedPage:
        try:
            p = self._doc[page]
            matrix = fitz.Matrix(zoom * dpr, zoom * dpr)
            pix = p.get_pixmap(matrix=matrix, annots=annots, alpha=alpha, colorspace=fitz.csRGB)
            return RenderedPage(
                width=pix.width,
                height=pix.height,
                stride=pix.stride,
                samples=bytes(pix.samples),
            )
        except Exception as exc:
            raise PdfOperationError(f"Could not render page {page + 1}: {exc}") from exc

    # ------------------------------------------------------------------- text
    def text_page(self, page: int) -> TextPage:
        try:
            p = self._doc[page]
            raw = p.get_text("rawdict")
            chars: list[TextChar] = []
            line_no = 0
            for block in raw.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        for ch in span.get("chars", []):
                            text = ch.get("c", "")
                            if text == "\n":
                                line_no += 1
                                continue
                            bbox = ch.get("bbox")
                            if not bbox:
                                continue
                            chars.append(TextChar(text=text, bbox=tuple(bbox), line=line_no))
                    line_no += 1
            r = p.rect
            return TextPage(chars=tuple(chars), width=float(r.width), height=float(r.height))
        except Exception as exc:
            raise PdfOperationError(f"Could not extract text from page {page + 1}: {exc}") from exc

    def page_text(self, page: int) -> str:
        """Return the page's text in reading order.

        The blocks are sorted by position rather than by the order they appear
        in the content stream, so an OCR layer that was written last still
        comes out where it is printed.
        """
        try:
            p = self._doc[page]
        except Exception as exc:
            raise PdfOperationError(f"Could not extract text: {exc}") from exc
        lines: list[str] = []
        for block in _reading_order_blocks(p):
            lines.extend(_block_text(block))
        return "\n".join(lines)

    def page_html(self, page: int) -> str:
        """Return a positioned HTML fragment for one page's text."""
        try:
            return self._doc[page].get_text("html")
        except Exception as exc:
            raise PdfOperationError(f"Could not convert page to HTML: {exc}") from exc

    def page_tables(self, page: int) -> list[list[list[str]]]:
        """Extract detected tables from one page as rows of cell text.

        Table detection is best-effort. A page with no ruled or aligned table
        returns an empty list; callers can fall back to plain text.
        """
        try:
            p = self._doc[page]
            finder = getattr(p, "find_tables", None)
            if finder is None:
                return []
            found = finder()
            tables: list[list[list[str]]] = []
            for table in getattr(found, "tables", []):
                rows: list[list[str]] = []
                for raw_row in table.extract() or []:
                    row = [
                        " ".join(str(cell or "").split())
                        for cell in (raw_row or [])
                    ]
                    if any(row):
                        rows.append(row)
                if rows:
                    tables.append(rows)
            return tables
        except Exception:
            return []

    def search_page(self, page: int, needle: str) -> list[SearchMatch]:
        if not needle:
            return []
        try:
            p = self._doc[page]
            rects = p.search_for(needle)
            matches: list[SearchMatch] = []
            for i, rect in enumerate(rects):
                snippet = ""
                try:
                    band = fitz.Rect(0, rect.y0 - 3, p.rect.width, rect.y1 + 3)
                    snippet = " ".join(p.get_textbox(band).split())[:220]
                except Exception:
                    snippet = needle
                matches.append(
                    SearchMatch(
                        page=page,
                        rects=(_rect_tuple(rect),),
                        snippet=snippet or needle,
                        index=i,
                    )
                )
            return matches
        except Exception:
            return []

    # ------------------------------------------------------------------ links
    def links(self, page: int) -> list[LinkInfo]:
        out: list[LinkInfo] = []
        try:
            for link in self._doc[page].get_links():
                rect = link.get("from")
                if rect is None:
                    continue
                uri = link.get("uri") or ""
                target = int(link.get("page", -1) if link.get("page") is not None else -1)
                out.append(LinkInfo(rect=_rect_tuple(rect), uri=uri, page=target))
        except Exception:
            pass
        return out

    # ------------------------------------------------------------ annotations
    def annotations(self, page: int | None = None) -> list[AnnotationInfo]:
        if page is not None:
            pages = [self._page(page)]
            base = page
        else:
            pages = [self._page(index) for index in range(self.page_count)]
            base = 0
        out: list[AnnotationInfo] = []
        for offset, p in enumerate(pages):
            pno = base + offset
            if p is None:
                continue
            try:
                annots = p.annots()
                if not annots:
                    continue
                for annot in annots:
                    try:
                        type_id = int(annot.type[0])
                        type_name = ANNOTATION_TYPE_NAMES.get(type_id, annot.type[1] or "Annotation")
                        # Links (1) and widgets (19) are page furniture
                        # rather than review markup, and redaction
                        # commands (14) are not drawn annotations.
                        # Ink drawings are 15 in PyMuPDF's numbering and
                        # must not be filtered out.
                        if type_id in (1, 14, 19):
                            continue
                        info = annot.info or {}
                        colors = annot.colors or {}
                        color = _color_tuple(colors.get("stroke")) or _color_tuple(colors.get("fill"))
                        out.append(
                            AnnotationInfo(
                                xref=int(annot.xref),
                                page=pno,
                                type_id=type_id,
                                type_name=type_name,
                                rect=_rect_tuple(annot.rect),
                                content=info.get("content") or "",
                                author=info.get("title") or "",
                                subject=info.get("subject") or "",
                                color=color,
                                opacity=float(annot.opacity if annot.opacity is not None else 1.0),
                                created=info.get("creationDate") or "",
                                modified=info.get("modDate") or "",
                            )
                        )
                    except Exception:
                        continue
            except Exception:
                continue
        return out

    def annotation(self, page: int, xref: int) -> AnnotationInfo | None:
        for item in self.annotations(page):
            if item.xref == xref:
                return item
        return None

    def _annot_by_xref(self, page: int, xref: int):
        """Load the annotation with ``xref`` from ``page``.

        ``page.annots()`` yields annotations without a parent link, and
        PyMuPDF refuses to delete those ("Annot is not bound to a page").
        ``load_annot`` attaches the owning page, so the annotation can be
        edited and deleted.

        The owning page must stay alive for as long as the annotation does:
        PyMuPDF binds ``annot.parent`` to a weak reference to that page
        object, and ``Document.__getitem__`` hands out a fresh page on every
        call.  The page is therefore kept alive by the engine and reused for
        every annotation operation on it.
        """
        page_obj = self._page(page)
        if page_obj is None:
            return None
        try:
            annot = page_obj.load_annot(int(xref))
        except Exception:
            return None
        if not annot:
            return None
        # Keep a strong reference so the page (and with it the annotation's
        # parent link) is not collected while the caller works with it.
        self._annot_refs[page] = (page_obj, annot)
        return annot

    def _page(self, page: int):
        """Return a stable page object for ``page``.

        ``Document.__getitem__`` creates a new page object on every call, and
        a page object carries the annotation cache that PyMuPDF needs to
        resolve an annotation back to its page.  Reusing one page object per
        index keeps those references valid.
        """
        try:
            page_obj = self._pages_cache.get(page)
        except AttributeError:  # pragma: no cover - defensive
            self._pages_cache = {}
            page_obj = None
        if page_obj is None:
            try:
                page_obj = self._doc[page]
            except Exception:
                return None
            self._pages_cache[page] = page_obj
        return page_obj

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
        if not quads:
            raise PdfOperationError("Select some text first.")
        p = self._doc[page]
        rects = [fitz.Rect(q) for q in quads if fitz.Rect(q).is_valid and not fitz.Rect(q).is_empty]
        if not rects:
            raise PdfOperationError("The selected text has no drawable area.")
        try:
            if kind == "highlight":
                annot = p.add_highlight_annot(quads=rects)
            elif kind == "underline":
                annot = p.add_underline_annot(quads=rects)
            elif kind == "strikeout":
                annot = p.add_strikeout_annot(quads=rects)
            elif kind == "squiggly":
                annot = p.add_squiggly_annot(quads=rects)
            else:
                raise PdfOperationError(f"Unknown markup type: {kind}")
            annot.set_colors(stroke=color)
            annot.set_info(title=author, content=content)
            annot.set_opacity(opacity)
            annot.update()
            return self._annot_info(p, page, annot)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not add annotation: {exc}") from exc

    def _annot_info(self, page_obj, page: int, annot) -> AnnotationInfo:
        info = annot.info or {}
        colors = annot.colors or {}
        type_id = int(annot.type[0])
        return AnnotationInfo(
            xref=int(annot.xref),
            page=page,
            type_id=type_id,
            type_name=ANNOTATION_TYPE_NAMES.get(type_id, annot.type[1] or "Annotation"),
            rect=_rect_tuple(annot.rect),
            content=info.get("content") or "",
            author=info.get("title") or "",
            subject=info.get("subject") or "",
            color=_color_tuple(colors.get("stroke")) or _color_tuple(colors.get("fill")),
            opacity=float(annot.opacity if annot.opacity is not None else 1.0),
            created=info.get("creationDate") or "",
            modified=info.get("modDate") or "",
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
        try:
            p = self._doc[page]
            annot = p.add_text_annot(point, text or " ", icon="Comment")
            annot.set_colors(stroke=color)
            annot.set_info(title=author, content=text)
            annot.update()
            return self._annot_info(p, page, annot)
        except Exception as exc:
            raise PdfOperationError(f"Could not add note: {exc}") from exc

    def add_freetext(
        self,
        page: int,
        rect: Sequence[float],
        text: str,
        *,
        author: str = "You",
        font_size: float = 12,
        color: tuple[float, float, float] = (0.13, 0.12, 0.10),
        fill: tuple[float, float, float] = (1.0, 1.0, 1.0),
        border: tuple[float, float, float] = (0.78, 0.75, 0.69),
    ) -> AnnotationInfo:
        try:
            p = self._page(page)
            if p is None:
                raise PdfOperationError(f"The page {page} does not exist.")
            r = fitz.Rect(rect)
            if r.is_empty or not r.is_valid:
                raise PdfOperationError("Text box is too small.")
            annot = self._create_freetext(p, r, text, font_size, color, fill, border)
            annot.set_info(title=author, content=text)
            annot.update()
            return self._annot_info(p, page, annot)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not add text box: {exc}") from exc

    def _create_freetext(
        self,
        page,
        rect,
        text: str,
        font_size: float,
        color: tuple[float, float, float],
        fill: tuple[float, float, float],
        border: tuple[float, float, float],
    ):
        """Create a FreeText annotation on PyMuPDF 1.x and 2.x.

        PyMuPDF 2.0 rejects ``border_color``/``border_width`` unless rich text
        is enabled. Rich text is not used here because it reinterprets the
        content as markup, so on 2.x the annotation is created without border
        arguments and the border is applied to the annotation dictionary
        afterwards.
        """
        common = {
            "fontsize": font_size,
            "text_color": color,
            "fill_color": fill,
        }
        try:
            return page.add_freetext_annot(
                rect,
                text,
                border_color=border,
                border_width=0.8,
                **common,
            )
        except (ValueError, TypeError):
            annot = page.add_freetext_annot(rect, text, **common)
            try:
                annot.set_border(width=0.8)
            except Exception:  # noqa: BLE001 - border styling is cosmetic
                pass
            try:
                self._doc.xref_set_key(
                    annot.xref, "C", f"[{border[0]} {border[1]} {border[2]}]"
                )
            except Exception:  # noqa: BLE001 - border styling is cosmetic
                pass
            return annot

    def add_rect(
        self,
        page: int,
        rect: Sequence[float],
        *,
        color: tuple[float, float, float] = (0.85, 0.33, 0.26),
        author: str = "You",
        content: str = "",
        width: float = 1.5,
    ) -> AnnotationInfo:
        try:
            p = self._page(page)
            if p is None:
                raise PdfOperationError(f"The page {page} does not exist.")
            r = fitz.Rect(rect)
            if r.is_empty:
                raise PdfOperationError("The shape is too small.")
            annot = p.add_rect_annot(r)
            annot.set_colors(stroke=color)
            annot.set_border(width=width)
            annot.set_info(title=author, content=content)
            annot.update()
            return self._annot_info(p, page, annot)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not add shape: {exc}") from exc

    def add_shape(
        self,
        page: int,
        rect: Sequence[float],
        kind: str = "rectangle",
        *,
        color: tuple[float, float, float] = (0.85, 0.33, 0.26),
        author: str = "You",
        width: float = 1.5,
    ) -> AnnotationInfo:
        """Add a rectangle, ellipse, line or arrow annotation.

        ``rect`` holds the bounding box ``[x0, y0, x1, y1]``.  Lines and
        arrows run from the top-left to the bottom-right corner of that box.
        """
        try:
            p = self._page(page)
            if p is None:
                raise PdfOperationError(f"The page {page} does not exist.")
            r = fitz.Rect(rect)
            if r.is_empty:
                raise PdfOperationError("The shape is too small.")
            shape = str(kind).lower()
            if shape == "ellipse":
                annot = p.add_circle_annot(r)
            elif shape in ("line", "arrow"):
                annot = p.add_line_annot(
                    fitz.Point(r.x0, r.y0), fitz.Point(r.x1, r.y1)
                )
                if shape == "arrow":
                    self._set_arrow_head(annot)
            elif shape == "rectangle":
                annot = p.add_rect_annot(r)
            else:
                raise PdfOperationError(f"Unknown shape type: {kind}")
            annot.set_colors(stroke=color)
            annot.set_border(width=width)
            annot.set_info(title=author)
            annot.update()
            return self._annot_info(p, page, annot)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not add the shape: {exc}") from exc

    @staticmethod
    def _set_arrow_head(annot) -> None:
        """Give a line annotation an arrow head at its end point.

        PyMuPDF renamed the line-ending constants in 2.0: the old
        ``PDF_ARROW_END`` became ``PDF_ANNOT_LE_OPEN_ARROW``.  Both spellings
        are tried so the studio works on either generation.
        """
        for name in ("PDF_ANNOT_LE_OPEN_ARROW", "PDF_ARROW_END"):
            code = getattr(fitz, name, None)
            if code is None:
                continue
            try:
                annot.set_line_ends(ends=code)
                return
            except Exception:
                continue
        # Older PyMuPDF builds expose the constant on the module but not the
        # keyword-only ``ends`` argument.
        code = getattr(fitz, "PDF_ARROW_END", None)
        if code is not None:
            try:
                annot.set_line_ends(None, code)
                return
            except Exception:
                pass
        # Arrow heads are cosmetic; a plain line is better than a failure.

    def add_ink(
        self,
        page: int,
        strokes: Sequence[Sequence[tuple[float, float]]],
        *,
        color: tuple[float, float, float] = (0.84, 0.24, 0.20),
        author: str = "You",
        width: float = 1.6,
    ) -> AnnotationInfo:
        try:
            p = self._page(page)
            if p is None:
                raise PdfOperationError(f"The page {page} does not exist.")
            clean = [[(float(x), float(y)) for x, y in stroke] for stroke in strokes if len(stroke) > 1]
            if not clean:
                raise PdfOperationError("Draw a stroke first.")
            annot = p.add_ink_annot(clean)
            annot.set_colors(stroke=color)
            annot.set_border(width=width)
            annot.set_info(title=author)
            annot.update()
            return self._annot_info(p, page, annot)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not add ink: {exc}") from exc

    def add_stamp(
        self,
        page: int,
        rect: Sequence[float],
        stamp: str = "Approved",
        *,
        author: str = "You",
    ) -> AnnotationInfo:
        try:
            p = self._doc[page]
            stamp_id = STAMP_NAMES.get(stamp, 0)
            annot = p.add_stamp_annot(fitz.Rect(rect), stamp=stamp_id)
            annot.set_info(title=author)
            annot.update()
            return self._annot_info(p, page, annot)
        except Exception as exc:
            raise PdfOperationError(f"Could not add stamp: {exc}") from exc

    def place_image(
        self,
        page: int,
        rect: Sequence[float],
        *,
        stream: bytes | None = None,
        path: str | None = None,
    ) -> None:
        try:
            kwargs = {"keep_proportion": True, "overlay": True}
            if stream is not None:
                kwargs["stream"] = stream
            elif path is not None:
                kwargs["filename"] = path
            else:
                raise PdfOperationError("No image supplied.")
            p = self._doc[page]
            p.insert_image(fitz.Rect(rect), **kwargs)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not place image: {exc}") from exc

    def insert_text(
        self,
        page: int,
        point: tuple[float, float],
        text: str,
        *,
        font_size: float = 12,
        color: tuple[float, float, float] = (0.13, 0.12, 0.10),
        font: str = "helv",
    ) -> None:
        try:
            p = self._doc[page]
            p.insert_text(point, text, fontsize=font_size, color=color, fontname=font)
        except Exception as exc:
            raise PdfOperationError(f"Could not add text: {exc}") from exc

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
        try:
            p = self._doc[page]
            remaining = p.insert_textbox(
                fitz.Rect(rect), text, fontsize=font_size, color=color, fontname="helv", align=align
            )
            if remaining < 0:
                raise PdfOperationError("The text does not fit in that box.")
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not add text: {exc}") from exc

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
        try:
            annot = self._annot_by_xref(page, xref)
            if annot is None:
                raise PdfOperationError("The annotation no longer exists.")
            info_kwargs = {}
            if content is not None:
                info_kwargs["content"] = content
            if author is not None:
                info_kwargs["title"] = author
            if info_kwargs:
                annot.set_info(**info_kwargs)
            if color is not None:
                annot.set_colors(stroke=color)
            if opacity is not None:
                annot.set_opacity(opacity)
            annot.update()
            return self._annot_info(self._doc[page], page, annot)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not update annotation: {exc}") from exc

    def delete_annotation(self, page: int, xref: int) -> None:
        try:
            annot = self._annot_by_xref(page, xref)
            if annot is None:
                raise PdfOperationError("The annotation no longer exists.")
            # The page that owns the annotation must be the one that deletes
            # it, otherwise MuPDF cannot resolve the annotation's page.
            page_obj = self._page(page)
            if page_obj is None:
                raise PdfOperationError("The page no longer exists.")
            page_obj.delete_annot(annot)
            self._annot_refs.pop(page, None)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not delete annotation: {exc}") from exc

    def flatten_annotations(self) -> None:
        # Deliberately not offered silently: flattening removes reviewability
        # and can invalidate signatures. This method exists for an explicit action.
        try:
            self._doc.bake(annots=True, widgets=False)
        except Exception as exc:
            raise PdfOperationError(f"Could not flatten annotations: {exc}") from exc

    def page_image_png(self, page: int, *, dpi: int = 300) -> tuple[bytes, int, int]:
        """Render one page as an RGB PNG for a local OCR engine.

        Annotations are deliberately excluded: comments and form appearances
        should not become searchable page text.
        """
        try:
            p = self._doc[page]
            zoom = max(72, min(600, int(dpi))) / 72.0
            pix = p.get_pixmap(
                matrix=fitz.Matrix(zoom, zoom),
                annots=False,
                alpha=False,
                colorspace=fitz.csRGB,
            )
            return pix.tobytes("png"), int(pix.width), int(pix.height)
        except Exception as exc:
            raise PdfOperationError(f"Could not render page {page + 1} for OCR: {exc}") from exc

    def page_image_info(self, page: int) -> PageImageInfo:
        """Describe what a page is made of, so OCR can be targeted.

        A page is treated as a scan when raster images cover most of it. That
        is the signal a real editor uses to decide whether a page needs OCR,
        instead of guessing from the character count alone.
        """
        try:
            p = self._doc[page]
            images = p.get_image_info()
            coverage = _image_coverage(p)
            try:
                text = p.get_text("text") or ""
            except Exception:
                text = ""
            chars = len(" ".join(text.split()))
        except Exception as exc:
            raise PdfOperationError(f"Could not inspect page {page + 1}: {exc}") from exc
        return PageImageInfo(
            image_count=len(images),
            coverage=coverage,
            text_chars=chars,
            has_text=chars > 0,
            scanned=coverage >= _SCANNED_COVERAGE,
        )

    def pages_needing_ocr(self) -> list[int]:
        """Page indexes that hold a scan with no searchable text layer."""
        pages: list[int] = []
        for index in range(self.page_count):
            try:
                info = self.page_image_info(index)
            except PdfError:
                continue
            if info.needs_ocr:
                pages.append(index)
        return pages

    def insert_ocr_lines(self, page: int, lines: Sequence[OcrLine]) -> int:
        """Place recognised lines as invisible, searchable text.

        Coordinates are normalised against the rendered page, so the caller
        does not need to know the render DPI. The PyMuPDF CJK font is used
        because it is bundled, small to embed, and covers Latin, Cyrillic and
        CJK text without shipping an extra font file. Render mode 3 keeps the
        added text invisible.

        The page-space region of every inserted line is remembered so a later
        edit can correct the visible scan, not just the invisible text.
        """
        try:
            p = self._doc[page]
            rect = p.rect
            inserted = 0
            regions: list[OcrRegion] = []
            for line in lines:
                text = " ".join(str(line.text).split())
                if not text:
                    continue
                x0 = rect.x0 + max(0.0, min(1.0, line.rect[0])) * rect.width
                y0 = rect.y0 + max(0.0, min(1.0, line.rect[1])) * rect.height
                x1 = rect.x0 + max(0.0, min(1.0, line.rect[2])) * rect.width
                y1 = rect.y0 + max(0.0, min(1.0, line.rect[3])) * rect.height
                height = y1 - y0
                if x1 - x0 < 0.5 or height < 0.5:
                    continue
                font_size = max(2.5, min(96.0, height * 0.80))
                point = fitz.Point(x0, y1 - font_size * 0.14)
                if p.rotation:
                    # OCR boxes are in displayed coordinates; insert_text works
                    # in the page's unrotated coordinate system.
                    point = point * p.derotation_matrix
                if any("\uac00" <= char <= "\ud7af" for char in text):
                    fontname = "korea"
                elif any(ord(char) > 255 for char in text):
                    fontname = "china-s"
                else:
                    fontname = "helv"
                natural_width = fitz.get_text_length(
                    text, fontname=fontname, fontsize=font_size
                )
                box_width = x1 - x0
                scale_x = 1.0
                if natural_width > box_width > 0:
                    # Invisible text can be condensed without changing the page.
                    # This keeps long OCR lines inside their original search box
                    # instead of letting insert_text clip the trailing words.
                    scale_x = max(0.05, box_width / natural_width)
                morph = (point, fitz.Matrix(scale_x, 1)) if scale_x < 0.999 else None
                p.insert_text(
                    point,
                    text,
                    fontsize=font_size,
                    fontname=fontname,
                    color=(0, 0, 0),
                    render_mode=3,
                    morph=morph,
                    overlay=True,
                )
                regions.append(
                    OcrRegion(
                        text=text,
                        rect=(x0, y0, x1, y1),
                        confidence=float(line.confidence or 0.0),
                        source="image",
                    )
                )
                inserted += 1
            if inserted:
                existing = self._ocr_regions.get(page, [])
                self._ocr_regions[page] = existing + regions
            return inserted
        except Exception as exc:
            raise PdfOperationError(f"OCR text layer failed on page {page + 1}: {exc}") from exc

    def ocr_regions(self, page: int) -> list[OcrRegion]:
        """Regions recognised by an OCR run in this session, for one page."""
        return list(self._ocr_regions.get(page, []))

    def clear_ocr_regions(self, page: int | None = None) -> None:
        """Forget tracked OCR regions, for example after a structural edit."""
        if page is None:
            self._ocr_regions.clear()
            return
        self._ocr_regions.pop(page, None)

    def _ocr_correction_target(
        self, page: int, bbox: tuple[float, float, float, float], font_name: str
    ) -> OcrRegion | None:
        """Return the OCR region a span belongs to, when it can be corrected.

        Two signals are accepted:

        * an explicit region recorded by an OCR run in this session; and
        * a base-14 font on a raster-dominated page, which means the text is an
          invisible OCR layer rather than real born-digital text.

        The second signal is what lets a document that was saved and reopened
        still be corrected, without storing extra metadata in the file.
        """
        try:
            self._doc[page]
        except Exception:
            return None
        rect = fitz.Rect(bbox)
        if rect.is_empty:
            return None
        for region in self._ocr_regions.get(page, []):
            area = fitz.Rect(region.rect)
            if area.is_empty:
                continue
            if area.contains(rect) or area.intersects(rect):
                return region
        try:
            if not _is_base_ocr_font(font_name):
                return None
            info = self.page_image_info(page)
        except PdfError:
            return None
        if not info.scanned:
            return None
        return OcrRegion(
            text="",
            rect=(rect.x0, rect.y0, rect.x1, rect.y1),
            confidence=0.0,
            source="inferred",
        )

    # ------------------------------------------------------------------- forms
    def form_fields(self) -> list[FormFieldInfo]:
        out: list[FormFieldInfo] = []
        for pno, p in enumerate(self._doc):
            try:
                widgets = p.widgets()
                if not widgets:
                    continue
                for w in widgets:
                    try:
                        ft = w.field_type_string or "Unknown"
                        value = w.field_value
                        if isinstance(value, bytes):
                            value = value.decode("utf-8", "replace")
                        out.append(
                            FormFieldInfo(
                                page=pno,
                                name=w.field_name or "",
                                label=w.field_label or w.field_name or "",
                                field_type=ft,
                                value=value,
                                rect=_rect_tuple(w.rect),
                                choices=tuple(w.choice_values or ()),
                                read_only=bool(int(w.field_flags or 0) & 1),
                                required=bool(int(w.field_flags or 0) & 2),
                                multiline=bool(int(w.field_flags or 0) & 4096),
                                is_signature=w.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE,
                            )
                        )
                    except Exception:
                        continue
            except Exception:
                continue
        return out

    def set_form_value(self, page: int, name: str, value) -> FormFieldInfo | None:
        try:
            p = self._doc[page]
            widgets = p.widgets()
            if not widgets:
                return None
            for w in widgets:
                if w.field_name != name:
                    continue
                if w.field_type in (fitz.PDF_WIDGET_TYPE_CHECKBOX, fitz.PDF_WIDGET_TYPE_RADIOBUTTON):
                    w.field_value = bool(value)
                else:
                    w.field_value = "" if value is None else str(value)
                w.update()
                ft = w.field_type_string or "Unknown"
                return FormFieldInfo(
                    page=page,
                    name=w.field_name or "",
                    label=w.field_label or w.field_name or "",
                    field_type=ft,
                    value=w.field_value,
                    rect=_rect_tuple(w.rect),
                    choices=tuple(w.choice_values or ()),
                    read_only=bool(int(w.field_flags or 0) & 1),
                    required=bool(int(w.field_flags or 0) & 2),
                    multiline=bool(int(w.field_flags or 0) & 4096),
                    is_signature=w.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE,
                )
        except Exception as exc:
            raise PdfOperationError(f"Could not update form field: {exc}") from exc
        return None

    def signature_fields(self) -> list[FormFieldInfo]:
        return [f for f in self.form_fields() if f.is_signature]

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
        """Create a new form field on a page.

        Supported field types: text, checkbox, radio, combo, list, signature
        """
        try:
            p = self._doc[page]
            r = fitz.Rect(rect)
            if r.is_empty or not r.is_valid:
                raise PdfOperationError("Field rectangle is invalid.")

            # Map field type to PyMuPDF constant
            type_map = {
                "text": fitz.PDF_WIDGET_TYPE_TEXT,
                "checkbox": fitz.PDF_WIDGET_TYPE_CHECKBOX,
                "radio": fitz.PDF_WIDGET_TYPE_RADIOBUTTON,
                "combo": fitz.PDF_WIDGET_TYPE_COMBOBOX,
                "list": fitz.PDF_WIDGET_TYPE_LISTBOX,
                "signature": fitz.PDF_WIDGET_TYPE_SIGNATURE,
            }
            ftype = type_map.get(field_type, fitz.PDF_WIDGET_TYPE_TEXT)

            # Create the widget
            widget = p.add_widget(rect=r, field_type=ftype)

            # Set field properties
            widget.field_name = name
            if label:
                widget.field_label = label
            widget.field_value = value or ""
            widget.field_flags = 0
            if required:
                widget.field_flags |= 1  # required flag
            if read_only:
                widget.field_flags |= 2  # read-only flag

            # Set choices for combo/list boxes
            if choices and field_type in ("combo", "list"):
                widget.choice_values = list(choices)

            widget.update()
            return FormFieldInfo(
                page=page,
                name=widget.field_name or "",
                label=widget.field_label or name,
                field_type=widget.field_type_string or field_type,
                value=widget.field_value,
                rect=_rect_tuple(widget.rect),
                choices=tuple(widget.choice_values or ()),
                read_only=bool(int(widget.field_flags or 0) & 2),
                required=bool(int(widget.field_flags or 0) & 1),
                multiline=bool(int(widget.field_flags or 0) & 4096),
                is_signature=widget.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE,
            )
        except PdfOperationError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not create form field: {exc}") from exc

    def delete_form_field(self, page: int, name: str) -> bool:
        """Delete a form field by name from a page."""
        try:
            p = self._doc[page]
            widgets = p.widgets()
            if not widgets:
                return False
            for w in widgets:
                if w.field_name == name:
                    p.delete_widget(w)
                    return True
            return False
        except Exception as exc:
            raise PdfOperationError(f"Could not delete form field: {exc}") from exc

    # ----------------------------------------------------------------- outline
    def outline(self) -> list[OutlineItem]:
        out: list[OutlineItem] = []
        try:
            for item in self._doc.get_toc(simple=True):
                if len(item) >= 3:
                    out.append(
                        OutlineItem(
                            level=int(item[0]),
                            title=str(item[1]),
                            page=max(0, int(item[2]) - 1) if item[2] else -1,
                        )
                    )
        except Exception:
            pass
        return out

    def set_outline(self, items: Iterable[tuple[int, str, int]]) -> None:
        try:
            self._doc.set_toc(list(items))
        except Exception as exc:
            raise PdfOperationError(f"Could not update bookmarks: {exc}") from exc

    def attachments(self) -> list[AttachmentInfo]:
        out: list[AttachmentInfo] = []
        try:
            for i, name in enumerate(self._doc.embfile_names()):
                info = {}
                try:
                    info = self._doc.embfile_info(name)
                except Exception:
                    pass
                out.append(
                    AttachmentInfo(
                        index=i,
                        name=name,
                        size=int(info.get("size") or info.get("length") or 0),
                        description=str(info.get("description") or ""),
                    )
                )
        except Exception:
            pass
        return out

    def attachment_bytes(self, name: str) -> bytes:
        try:
            return self._doc.embfile_get(name)
        except Exception as exc:
            raise PdfOperationError(f"Could not read attachment: {exc}") from exc

    def add_attachment(self, path: str, name: str | None = None) -> None:
        try:
            self._doc.embfile_add(name or Path(path).name, Path(path).read_bytes())
        except Exception as exc:
            raise PdfOperationError(f"Could not add attachment: {exc}") from exc

    def remove_attachment(self, name: str) -> None:
        try:
            self._doc.embfile_del(name)
        except Exception as exc:
            raise PdfOperationError(f"Could not remove attachment: {exc}") from exc

    # ---------------------------------------------------------------- page ops
    def _invalidate_pages(self) -> None:
        """Drop the cached page objects after the page tree changed.

        A cached page object refers to the page tree as it was when it was
        loaded, so it must not survive a delete, move or reorder.
        """
        self._pages_cache.clear()
        self._annot_refs.clear()

    def rotate_page(self, page: int, delta: int) -> None:
        try:
            p = self._page(page)
            if p is None:
                raise PdfOperationError(f"The page {page} does not exist.")
            p.set_rotation((int(p.rotation) + int(delta)) % 360)
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not rotate page: {exc}") from exc

    def rotate_pages(self, pages: Sequence[int], delta: int) -> None:
        for pno in pages:
            self.rotate_page(pno, delta)

    def delete_pages(self, pages: Sequence[int]) -> None:
        try:
            for pno in sorted(set(pages), reverse=True):
                self._doc.delete_page(pno)
            self._invalidate_pages()
        except Exception as exc:
            raise PdfOperationError(f"Could not delete pages: {exc}") from exc

    def move_page(self, source: int, target: int) -> None:
        try:
            self._doc.move_page(source, target)
            self._invalidate_pages()
        except Exception as exc:
            raise PdfOperationError(f"Could not move page: {exc}") from exc

    def reorder_pages(self, order: Sequence[int]) -> None:
        if sorted(order) != list(range(self.page_count)):
            raise PdfOperationError("The page order is invalid.")
        target = [int(index) for index in order]
        if target == list(range(self.page_count)):
            return
        try:
            # ``Document.select`` rebuilds the page tree.  The page objects
            # are therefore stale afterwards and must not be reused.
            self._doc.select(target)
            self._invalidate_pages()
        except Exception as exc:
            raise PdfOperationError(f"Could not reorder pages: {exc}") from exc

    def duplicate_page(self, page: int) -> None:
        try:
            self._doc.copy_page(page, page + 1)
            self._invalidate_pages()
        except Exception as exc:
            raise PdfOperationError(f"Could not duplicate page: {exc}") from exc

    def insert_blank_page(self, at: int) -> None:
        try:
            if self.page_count:
                w, h = self.page_size(min(max(at - 1, 0), self.page_count - 1))
            else:
                w, h = 595, 842
            self._doc.new_page(pno=at, width=w, height=h)
            self._invalidate_pages()
        except Exception as exc:
            raise PdfOperationError(f"Could not insert a blank page: {exc}") from exc

    def insert_pdf(self, at: int, path: str, password: str | None = None) -> None:
        try:
            with fitz.open(path) as source:
                if source.needs_pass:
                    if not password or not source.authenticate(password):
                        raise PdfPasswordRequired("The inserted PDF requires a password.")
                self._doc.insert_pdf(source, start_at=at)
            self._invalidate_pages()
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not insert PDF: {exc}") from exc

    def extract_pages(self, pages: Sequence[int], output_path: str) -> None:
        try:
            out = fitz.open()
            for pno in pages:
                out.insert_pdf(self._doc, from_page=pno, to_page=pno)
            self._write_atomic(out, output_path)
            out.close()
        except Exception as exc:
            raise PdfOperationError(f"Could not extract pages: {exc}") from exc

    def split(self, ranges: Sequence[tuple[int, int]], output_dir: str, prefix: str) -> list[str]:
        paths: list[str] = []
        try:
            for i, (start, end) in enumerate(ranges, 1):
                out = fitz.open()
                out.insert_pdf(self._doc, from_page=start, to_page=end)
                path = str(Path(output_dir) / f"{prefix}_{i:02d}_{start + 1}-{end + 1}.pdf")
                self._write_atomic(out, path)
                out.close()
                paths.append(path)
        except Exception as exc:
            raise PdfOperationError(f"Could not split the document: {exc}") from exc
        return paths

    def merge(self, at: int, data: bytes) -> None:
        try:
            with fitz.open(stream=data, filetype="pdf") as source:
                self._doc.insert_pdf(source, start_at=at)
        except Exception as exc:
            raise PdfOperationError(f"Could not merge PDF: {exc}") from exc

    # ---------------------------------------------------------- text editing
    def text_span_at(self, page: int, x: float, y: float) -> TextSpanInfo | None:
        """Return the text span at a page-space point, if one is there."""
        try:
            p = self._doc[page]
            for block in _reading_order_blocks(p):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text = str(span.get("text", ""))
                        if not text:
                            continue
                        bbox = tuple(float(value) for value in span.get("bbox", (0, 0, 0, 0)))
                        if not (
                            bbox[0] - 1.5 <= x <= bbox[2] + 1.5
                            and bbox[1] - 1.5 <= y <= bbox[3] + 1.5
                        ):
                            continue
                        size = float(span.get("size", 12.0) or 12.0)
                        origin = span.get("origin") or (bbox[0], bbox[3] - 0.2 * size)
                        return TextSpanInfo(
                            text=text,
                            rect=bbox,
                            origin=(float(origin[0]), float(origin[1])),
                            font=_builtin_font_for_span(span),
                            size=size,
                            color=_rgb_from_int(span.get("color", 0)),
                            raw_font=str(span.get("font", "")),
                        )
            return None
        except Exception as exc:  # noqa: BLE001 - engine errors are normalised
            raise PdfOperationError(
                f"Could not inspect text on page {page + 1}: {exc}"
            ) from exc

    def replace_span(self, page: int, span: TextSpanInfo, replacement: str) -> bool:
        """Replace one text span in place, preserving its font size and colour.

        When the span belongs to an OCR text layer on a scanned page, the
        visible scan underneath is corrected as well: the old glyphs are
        painted over with the sampled paper colour and the replacement is
        drawn visibly on top. Editing a recognised word therefore changes what
        the page looks like, not only what it contains.
        """
        if replacement == span.text:
            return False
        try:
            p = self._doc[page]
            rect = fitz.Rect(span.rect)
            region = self._ocr_correction_target(
                page, span.rect, span.raw_font or span.font
            )
            p.add_redact_annot(rect, fill=False)
            if not p.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                text=fitz.PDF_REDACT_TEXT_REMOVE,
            ):
                raise PdfOperationError("The text edit could not be applied.")
            font = span.font
            color = span.color
            if region is not None:
                ink, bold = self._correct_visible_scan(p, rect, region)
                if ink is not None:
                    color = ink
                if bold and font in ("helv", "hebi"):
                    font = "hebo"
            _draw_text_in_rect(
                p,
                rect,
                span.origin,
                replacement.replace("\n", " "),
                span.size,
                font,
                color,
            )
            return True
        except PdfError:
            raise
        except Exception as exc:  # noqa: BLE001 - engine errors are normalised
            raise PdfOperationError(f"Could not edit text: {exc}") from exc

    def _correct_visible_scan(
        self, page, rect: "fitz.Rect", region: OcrRegion
    ) -> tuple[tuple[float, float, float] | None, bool]:
        """Paint over the scanned glyphs under a recognised region.

        The patch uses the paper colour sampled from the page, so a cream or
        grey scan does not gain a white box. The sampled ink colour and weight
        are returned so the replacement text can be drawn to match the scan.
        """
        try:
            area = fitz.Rect(region.rect)
            if area.is_empty:
                area = fitz.Rect(rect)
            padding = max(0.5, area.height * 0.12)
            patch = fitz.Rect(
                area.x0 - padding,
                area.y0 - padding * 0.6,
                area.x1 + padding,
                area.y1 + padding * 0.6,
            )
            background = _sample_background_color(page, patch)
            page.draw_rect(patch, color=None, fill=background, width=0, overlay=True)
        except Exception:
            return (None, False)
        try:
            ink = _sample_ink_color(page, area)
            bold = _estimate_bold(page, area)
        except Exception:
            ink, bold = None, False
        return ink, bold

    def replace_text(
        self,
        search: str,
        replacement: str,
        *,
        case_sensitive: bool = True,
        pages: Sequence[int] | None = None,
    ) -> int:
        """Replace matching single-line text spans in place.

        PDF has no paragraph flow, so this is an Acrobat-style in-place edit:
        the matching span is removed and the replacement is drawn at the same
        baseline with the nearest built-in font and the original size/colour.
        Long replacements are compressed to the original span width. Use the
        PDF-to-Word export when the document needs true reflow editing.
        """
        if not search:
            raise PdfOperationError("Enter the text to find.")
        selected = None if pages is None else {int(p) for p in pages}
        pattern = None if case_sensitive else re.compile(re.escape(search), re.IGNORECASE)
        total = 0
        try:
            for page_index in range(self.page_count):
                if selected is not None and page_index not in selected:
                    continue
                p = self._doc[page_index]
                matches: list[tuple[dict, str, int]] = []
                for block in _reading_order_blocks(p):
                    if block.get("type") != 0:
                        continue
                    for line in block.get("lines", []):
                        for span in line.get("spans", []):
                            text = str(span.get("text", ""))
                            if not text:
                                continue
                            if case_sensitive:
                                if search not in text:
                                    continue
                                new_text = text.replace(search, replacement)
                                occurrences = text.count(search)
                            else:
                                found = list(pattern.finditer(text))
                                if not found:
                                    continue
                                new_text = pattern.sub(replacement, text)
                                occurrences = len(found)
                            if new_text == text:
                                continue
                            matches.append((span, new_text.replace("\n", " "), occurrences))
                if not matches:
                    continue
                for span, _new_text, _occurrences in matches:
                    rect = fitz.Rect(span.get("bbox", (0, 0, 0, 0)))
                    if not rect.is_empty:
                        p.add_redact_annot(rect, fill=False)
                if not p.apply_redactions(
                    images=fitz.PDF_REDACT_IMAGE_NONE,
                    graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                    text=fitz.PDF_REDACT_TEXT_REMOVE,
                ):
                    raise PdfOperationError("The text replacement could not be applied.")
                for span, new_text, occurrences in matches:
                    total += occurrences
                    if not new_text:
                        continue
                    bbox = fitz.Rect(span.get("bbox", (0, 0, 0, 0)))
                    size = float(span.get("size", 12.0) or 12.0)
                    origin = span.get("origin") or (bbox.x0, bbox.y1 - 0.2 * size)
                    region = self._ocr_correction_target(
                        page_index, tuple(bbox), str(span.get("font", ""))
                    )
                    font = _builtin_font_for_span(span)
                    color = _rgb_from_int(span.get("color", 0))
                    if region is not None:
                        ink, bold = self._correct_visible_scan(p, bbox, region)
                        if ink is not None:
                            color = ink
                        if bold and font in ("helv", "hebi"):
                            font = "hebo"
                    _draw_text_in_rect(
                        p,
                        bbox,
                        (float(origin[0]), float(origin[1])),
                        new_text,
                        size,
                        font,
                        color,
                    )
            return total
        except PdfError:
            raise
        except Exception as exc:  # noqa: BLE001 - engine errors are normalised
            raise PdfOperationError(f"Could not replace text: {exc}") from exc

    # --------------------------------------------------------------- redaction
    def redact(self, page: int, rects: Sequence[Sequence[float]]) -> None:
        try:
            p = self._doc[page]
            for rect in rects:
                r = fitz.Rect(rect)
                if not r.is_empty:
                    p.add_redact_annot(r, fill=(0.998, 0.996, 0.988))
            if not p.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_PIXELS,
                graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                text=fitz.PDF_REDACT_TEXT_REMOVE,
            ):
                raise PdfOperationError("The redaction could not be applied.")
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not redact the page: {exc}") from exc

    # ---------------------------------------------------------------- metadata
    def metadata(self) -> Metadata:
        m = self._doc.metadata or {}
        return Metadata(
            title=str(m.get("title") or ""),
            author=str(m.get("author") or ""),
            subject=str(m.get("subject") or ""),
            keywords=str(m.get("keywords") or ""),
            creator=str(m.get("creator") or ""),
            producer=str(m.get("producer") or ""),
            creation_date=str(m.get("creationDate") or ""),
            mod_date=str(m.get("modDate") or ""),
            format=str(m.get("format") or "PDF"),
        )

    def set_metadata(self, metadata: Metadata) -> None:
        try:
            self._doc.set_metadata(metadata.as_dict())
        except Exception as exc:
            raise PdfOperationError(f"Could not update metadata: {exc}") from exc

    def clean_metadata(self) -> None:
        try:
            m = self._doc.metadata or {}
            keep = {k: m.get(k, "") for k in ("creationDate", "modDate")}
            keep.update({"title": "", "author": "", "subject": "", "keywords": "", "creator": "", "producer": ""})
            self._doc.set_metadata(keep)
            try:
                self._doc.del_xml_metadata()
            except Exception:
                pass
        except Exception as exc:
            raise PdfOperationError(f"Could not clean metadata: {exc}") from exc

    def sanitize(self, *, remove_attachments: bool = True, remove_links: bool = True) -> None:
        try:
            self._doc.scrub(
                attached_files=remove_attachments,
                embedded_files=remove_attachments,
                hidden_text=True,
                javascript=True,
                metadata=True,
                xml_metadata=True,
                thumbnails=True,
                remove_links=remove_links,
                reset_fields=False,
                reset_responses=False,
                clean_pages=False,
                redactions=False,
            )
        except Exception as exc:
            raise PdfOperationError(f"Could not sanitize the document: {exc}") from exc

    # --------------------------------------------------------------- stamping
    def add_watermark(
        self,
        text: str,
        *,
        opacity: float = 0.18,
        diagonal: bool = True,
        color: tuple[float, float, float] = (0.32, 0.34, 0.32),
    ) -> None:
        try:
            for page in self._doc:
                rect = page.rect
                font_size = max(18.0, min(72.0, rect.width / max(len(text) * 0.62, 1)))
                if diagonal:
                    matrix = fitz.Matrix(45)
                    width = fitz.get_text_length(text, fontname="helv", fontsize=font_size)
                    pivot = fitz.Point(rect.x0 + rect.width / 2, rect.y0 + rect.height / 2)
                    point = fitz.Point(
                        rect.x0 + rect.width / 2 - width / 2,
                        rect.y0 + rect.height / 2 + font_size * 0.34,
                    )
                    page.insert_text(
                        point,
                        text,
                        fontsize=font_size,
                        fontname="helv",
                        color=color,
                        fill_opacity=max(0.02, min(0.9, opacity)),
                        overlay=True,
                        morph=(pivot, matrix),
                    )
                else:
                    page.insert_textbox(
                        fitz.Rect(
                            rect.x0 + 24,
                            rect.y0 + rect.height * 0.38,
                            rect.x1 - 24,
                            rect.y0 + rect.height * 0.62,
                        ),
                        text,
                        fontsize=font_size,
                        fontname="helv",
                        color=color,
                        fill_opacity=max(0.02, min(0.9, opacity)),
                        align=fitz.TEXT_ALIGN_CENTER,
                    )
        except Exception as exc:
            raise PdfOperationError(f"Could not add the watermark: {exc}") from exc

    def add_page_numbers(self, *, position: str = "bottom", start: int = 1) -> None:
        try:
            for i, page in enumerate(self._doc):
                label = str(start + i)
                rect = page.rect
                font_size = 9.0
                width = fitz.get_text_length(label, fontname="helv", fontsize=font_size)
                if position == "top_right":
                    point = fitz.Point(rect.x1 - 42 - width, rect.y0 + 22)
                elif position == "bottom_right":
                    point = fitz.Point(rect.x1 - 42 - width, rect.y1 - 16)
                else:
                    point = fitz.Point(rect.x0 + (rect.width - width) / 2, rect.y1 - 16)
                page.insert_text(
                    point,
                    label,
                    fontsize=font_size,
                    fontname="helv",
                    color=(0.25, 0.25, 0.23),
                    overlay=True,
                )
        except Exception as exc:
            raise PdfOperationError(f"Could not add page numbers: {exc}") from exc

    # ------------------------------------------------------------------- stats
    def stats(self) -> DocumentStats:
        fields = self.form_fields()
        sigs = [f for f in fields if f.is_signature]
        sizes = self.page_sizes
        return DocumentStats(
            page_count=self.page_count,
            file_size=self.file_size(),
            encrypted=self.is_encrypted,
            signed=bool(sigs),
            form_fields=len(fields),
            annotations=len(self.annotations()),
            attachments=len(self.attachments()),
            pdf_version=self.pdf_version(),
            page_size=sizes[0] if sizes else (0, 0),
            metadata=self.metadata(),
        )

    # -------------------------------------------------------------------- save
    def save_to(
        self,
        path: str,
        *,
        user_password: str | None = None,
        owner_password: str | None = None,
        permissions: int = 4095,
        garbage: int = 3,
        deflate: bool = True,
        keep_encryption: bool = False,
        encryption: str | int | None = None,
    ) -> None:
        try:
            kwargs = {"garbage": garbage, "deflate": deflate}
            if user_password or owner_password:
                kwargs.update(
                    encryption=encryption_constant(encryption),
                    owner_pw=owner_password or user_password,
                    user_pw=user_password,
                    permissions=permissions,
                )
            elif keep_encryption and self.is_encrypted:
                # Preserve the existing encryption dictionary: owner password,
                # permissions, and algorithm. Re-encrypting with the user
                # password would silently promote it to owner and drop
                # restrictions.
                kwargs.update(encryption=fitz.PDF_ENCRYPT_KEEP)
            else:
                kwargs.update(encryption=fitz.PDF_ENCRYPT_NONE)
            # Write to a sibling temporary file first, validate, then replace.
            target = Path(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".pdfstudio-", suffix=".pdf", dir=str(target.parent))
            os.close(fd)
            try:
                self._doc.save(tmp, **kwargs)
                check = fitz.open(tmp)
                if check.page_count == 0:
                    check.close()
                    raise PdfOperationError("The saved file has no pages.")
                check.close()
                os.replace(tmp, target)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        except PdfError:
            raise
        except Exception as exc:
            raise PdfOperationError(f"Could not save the document: {exc}") from exc

    def save_bytes(self, **kwargs) -> bytes:
        try:
            return self._doc.tobytes(garbage=int(kwargs.get("garbage", 3)), deflate=True)
        except Exception as exc:
            raise PdfOperationError(f"Could not serialise the document: {exc}") from exc

    @staticmethod
    def _write_atomic(doc, output_path: str, *, garbage: int = 3, deflate: bool = True) -> None:
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".pdfstudio-", suffix=".pdf", dir=str(target.parent))
        os.close(fd)
        try:
            doc.save(tmp, garbage=garbage, deflate=deflate)
            check = fitz.open(tmp)
            if check.page_count == 0:
                check.close()
                raise PdfOperationError("The output has no pages.")
            check.close()
            os.replace(tmp, target)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


# ---------------------------------------------------------------- file helpers


def merge_files(paths: Sequence[str], output: str) -> int:
    """Merge PDFs into a new file. Returns page count."""
    if not paths:
        raise PdfOperationError("Choose at least one PDF to merge.")
    try:
        out = fitz.open()
        total = 0
        for path in paths:
            doc = fitz.open(path)
            try:
                if doc.needs_pass:
                    raise PdfPasswordRequired(f"'{Path(path).name}' is password-protected.")
                out.insert_pdf(doc)
                total += doc.page_count
            finally:
                doc.close()
        if total == 0:
            out.close()
            raise PdfOperationError("There are no pages to merge.")
        PdfEngineDocument._write_atomic(out, output)
        out.close()
        return total
    except PdfError:
        raise
    except Exception as exc:
        raise PdfOperationError(f"Could not merge the files: {exc}") from exc


def images_to_pdf(
    images: Sequence[str],
    output: str,
    page_size: str = "fit",
    *,
    orientation: str = "auto",
) -> int:
    """Create a PDF from images. Returns page count."""
    if not images:
        raise PdfOperationError("Choose at least one image.")
    try:
        out = fitz.open()
        for image_path in images:
            img = fitz.open(image_path)
            try:
                rect = img[0].rect
            finally:
                img.close()
            if page_size in ("a4", "letter"):
                width, height = _page_dimensions(page_size, orientation)
                page = out.new_page(width=width, height=height)
                target = fitz.Rect(36, 36, width - 36, height - 36)
            else:
                page = out.new_page(width=rect.width, height=rect.height)
                target = fitz.Rect(0, 0, rect.width, rect.height)
            # Fit image inside the target rect, preserving aspect ratio.
            scale = min(target.width / max(rect.width, 1), target.height / max(rect.height, 1))
            w = rect.width * scale
            h = rect.height * scale
            x0 = target.x0 + (target.width - w) / 2
            y0 = target.y0 + (target.height - h) / 2
            page.insert_image(fitz.Rect(x0, y0, x0 + w, y0 + h), filename=image_path)
        count = out.page_count
        PdfEngineDocument._write_atomic(out, output)
        out.close()
        return count
    except PdfError:
        raise
    except Exception as exc:
        raise PdfOperationError(f"Could not create the PDF: {exc}") from exc


def pdf_to_images_file(
    path: str,
    output_dir: str,
    *,
    fmt: str = "png",
    dpi: int = 150,
    page_callback=None,
) -> list[str]:
    """Render each page of a PDF to an image. Used by background conversion."""
    outputs: list[str] = []
    try:
        doc = fitz.open(path)
        try:
            if doc.needs_pass:
                raise PdfPasswordRequired("The PDF is password-protected.")
            zoom = max(0.1, dpi / 72.0)
            for i, page in enumerate(doc):
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), annots=True)
                out = Path(output_dir) / f"{Path(path).stem}_page_{i + 1:03d}.{fmt}"
                if fmt.lower() in ("jpg", "jpeg"):
                    pix.save(str(out), jpg_quality=92)
                else:
                    pix.save(str(out))
                outputs.append(str(out))
                if page_callback is not None:
                    page_callback(i + 1, doc.page_count)
        finally:
            doc.close()
        return outputs
    except PdfError:
        raise
    except Exception as exc:
        raise PdfOperationError(f"Could not export images: {exc}") from exc


def pdf_to_text_file(path: str, output_path: str, page_callback=None) -> str:
    try:
        doc = fitz.open(path)
        try:
            if doc.needs_pass:
                raise PdfPasswordRequired("The PDF is password-protected.")
            chunks = []
            for i, page in enumerate(doc):
                chunks.append(f"\n\n===== Page {i + 1} =====\n\n")
                chunks.append(page.get_text("text"))
                if page_callback is not None:
                    page_callback(i + 1, doc.page_count)
            Path(output_path).parent.mkdir(parents=True, exist_ok=True)
            Path(output_path).write_text("".join(chunks), encoding="utf-8")
            return output_path
        finally:
            doc.close()
    except PdfError:
        raise
    except Exception as exc:
        raise PdfOperationError(f"Could not export text: {exc}") from exc


def compress_pdf(path: str, output_path: str, *, preset: str = "balanced") -> tuple[int, int]:
    """Save a compressed copy. Returns (before_bytes, after_bytes)."""
    garbage = {"light": 1, "balanced": 3, "strong": 4}.get(preset, 3)
    try:
        doc = fitz.open(path)
        try:
            if doc.needs_pass:
                raise PdfPasswordRequired("The PDF is password-protected.")
            if preset == "strong":
                doc.scrub(
                    attached_files=False,
                    embedded_files=False,
                    hidden_text=True,
                    javascript=True,
                    metadata=False,
                    xml_metadata=False,
                    thumbnails=True,
                    remove_links=False,
                    reset_fields=False,
                    reset_responses=False,
                    clean_pages=False,
                    redactions=False,
                )
            try:
                doc.subset_fonts()
            except Exception:
                pass
            PdfEngineDocument._write_atomic(doc, output_path, garbage=garbage)
        finally:
            doc.close()
        return (os.path.getsize(path), os.path.getsize(output_path))
    except PdfError:
        raise
    except Exception as exc:
        raise PdfOperationError(f"Could not compress the PDF: {exc}") from exc


def compress_data(data: bytes, output_path: str, *, preset: str = "balanced") -> tuple[int, int]:
    """Compress an in-memory document (including unsaved edits)."""
    garbage = {"light": 1, "balanced": 3, "strong": 4}.get(preset, 3)
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        try:
            if preset == "strong":
                doc.scrub(
                    attached_files=False,
                    embedded_files=False,
                    hidden_text=True,
                    javascript=True,
                    metadata=False,
                    xml_metadata=False,
                    thumbnails=True,
                    remove_links=False,
                    reset_fields=False,
                    reset_responses=False,
                    clean_pages=False,
                    redactions=False,
                )
            try:
                doc.subset_fonts()
            except Exception:
                pass
            PdfEngineDocument._write_atomic(doc, output_path, garbage=garbage)
        finally:
            doc.close()
        return (len(data), os.path.getsize(output_path))
    except PdfError:
        raise
    except Exception as exc:
        raise PdfOperationError(f"Could not compress the PDF: {exc}") from exc


def pdf_to_images_data(
    data: bytes,
    output_dir: str,
    *,
    fmt: str = "png",
    dpi: int = 150,
    page_callback=None,
    stem: str = "document",
) -> list[str]:
    """Render pages from in-memory PDF bytes. Used for unsaved documents."""
    outputs: list[str] = []
    try:
        doc = fitz.open(stream=data, filetype="pdf")
        try:
            zoom = max(0.1, dpi / 72.0)
            safe_stem = "".join(c for c in stem if c.isalnum() or c in "-_ ").strip() or "document"
            for i, page in enumerate(doc):
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), annots=True)
                out = Path(output_dir) / f"{safe_stem}_page_{i + 1:03d}.{fmt}"
                if fmt.lower() in ("jpg", "jpeg"):
                    pix.save(str(out), jpg_quality=92)
                else:
                    pix.save(str(out))
                outputs.append(str(out))
                if page_callback is not None:
                    page_callback(i + 1, doc.page_count)
        finally:
            doc.close()
        return outputs
    except PdfError:
        raise
    except Exception as exc:
        raise PdfOperationError(f"Could not export images: {exc}") from exc


_STORY_CSS = """
html, body { margin: 0; padding: 0; }
body {
  font-family: Helvetica, Arial, sans-serif;
  font-size: 10.5pt;
  line-height: 1.42;
  color: #1d1d1f;
}
h1, h2, h3, h4, h5, h6 { margin: 0.55em 0 0.22em; line-height: 1.18; }
h1 { font-size: 21pt; }
h2 { font-size: 17pt; }
h3 { font-size: 14pt; }
h4 { font-size: 12pt; }
p { margin: 0 0 0.55em; }
ul, ol { margin: 0 0 0.6em 1.25em; padding: 0; }
li { margin: 0 0 0.22em; }
table { border-collapse: collapse; width: 100%; margin: 0.4em 0 0.9em; }
th, td { border: 1px solid #9a9a9a; padding: 3.5pt 4.5pt; vertical-align: top; }
th { background: #ececec; font-weight: bold; }
code, pre { font-family: Courier, monospace; font-size: 9pt; }
pre { white-space: pre-wrap; margin: 0 0 0.7em; }
blockquote { margin: 0.5em 0 0.7em 1em; padding-left: 0.8em; border-left: 2pt solid #b0b0b0; }
img { max-width: 100%; }
.sheet-title { font-size: 15pt; font-weight: bold; margin: 0 0 6pt; }
.note { color: #666; font-size: 8.5pt; margin-top: 4pt; }
.slide { position: relative; overflow: hidden; }
"""


def _page_dimensions(
    page_size: str | tuple[float, float] | None,
    orientation: str = "auto",
    *,
    fallback: tuple[float, float] = (595.276, 841.89),
) -> tuple[float, float]:
    """Resolve a paper name or explicit size, applying portrait/landscape."""
    if isinstance(page_size, (tuple, list)) and len(page_size) == 2:
        width, height = float(page_size[0]), float(page_size[1])
    else:
        name = str(page_size or "a4").lower()
        if name in ("letter", "us-letter"):
            rect = fitz.paper_rect("letter")
        elif name in ("a4", "auto"):
            rect = fitz.paper_rect("a4")
        else:
            rect = fitz.paper_rect("a4")
        width, height = float(rect.width), float(rect.height)
    if width <= 0 or height <= 0:
        width, height = fallback
    if orientation == "landscape" and height > width:
        width, height = height, width
    elif orientation == "portrait" and width > height:
        width, height = height, width
    return width, height


def _story_pdf(
    html_text: str,
    output_path: str,
    *,
    width: float,
    height: float,
    margin: float = 54.0,
    archive_dir: str | None = None,
    title: str = "",
    author: str = "",
    extra_css: str = "",
) -> None:
    """Lay out HTML with PyMuPDF Story and write one PDF atomically."""
    media = fitz.Rect(0, 0, width, height)
    inset = max(0.0, min(margin, min(width, height) / 3.0))
    where = fitz.Rect(inset, inset, width - inset, height - inset)
    css = _STORY_CSS + (extra_css or "")
    archive = None
    if archive_dir:
        try:
            archive = fitz.Archive(str(archive_dir))
        except Exception:
            archive = None
    try:
        with tempfile.TemporaryDirectory(prefix="pdfstudio-html-") as folder:
            temp_pdf = str(Path(folder) / "layout.pdf")
            story = fitz.Story(html=html_text, user_css=css, archive=archive)

            def rectfn(_rect_num, _filled):
                return media, where, fitz.Identity

            writer = fitz.DocumentWriter(temp_pdf)
            try:
                story.write(writer, rectfn)
            finally:
                writer.close()
            with fitz.open(temp_pdf) as doc:
                if doc.page_count == 0:
                    raise PdfOperationError("The imported document produced no pages.")
                metadata = {
                    "title": title or "",
                    "author": author or "",
                    "creator": "PDF Studio",
                    "producer": "PDF Studio import",
                }
                doc.set_metadata(metadata)
                PdfEngineDocument._write_atomic(doc, output_path)
    except PdfError:
        raise
    except Exception as exc:  # noqa: BLE001 - Story raises mixed errors
        raise PdfOperationError(f"Could not lay out the imported document: {exc}") from exc


def html_to_pdf(
    html_text: str,
    output: str,
    *,
    page_size: str | tuple[float, float] = "a4",
    orientation: str = "auto",
    margin: float = 54.0,
    archive_dir: str | None = None,
    title: str = "",
    author: str = "",
    extra_css: str = "",
    progress=None,
) -> str:
    """Render an HTML fragment to a paginated PDF without a browser."""
    if progress is not None:
        progress("Laying out document", 0, 2)
    width, height = _page_dimensions(page_size, orientation)
    _story_pdf(
        html_text,
        output,
        width=width,
        height=height,
        margin=margin,
        archive_dir=archive_dir,
        title=title,
        author=author,
        extra_css=extra_css,
    )
    if progress is not None:
        progress("PDF written", 2, 2)
    return output


def slides_to_pdf(
    slides: Sequence[dict],
    output: str,
    *,
    page_size: str | tuple[float, float] = "auto",
    orientation: str = "auto",
    title: str = "",
    author: str = "",
    progress=None,
) -> str:
    """Render presentation slide HTML fragments to a PDF.

    Each slide item supplies ``html``, ``width``, ``height`` and an optional
    ``images`` mapping of archive file names to bytes. With ``page_size="auto"``
    the original slide dimensions are preserved; otherwise every slide is
    scaled onto the requested paper size.
    """
    if not slides:
        raise PdfOperationError("The presentation has no slides.")
    try:
        with tempfile.TemporaryDirectory(prefix="pdfstudio-slides-") as folder:
            folder_path = Path(folder)
            rendered: list[str] = []
            for index, slide in enumerate(slides):
                if progress is not None:
                    progress("Rendering slides", index, len(slides))
                width = float(slide.get("width") or 720.0)
                height = float(slide.get("height") or 540.0)
                slide_dir = folder_path / f"slide-{index + 1}"
                slide_dir.mkdir(parents=True, exist_ok=True)
                for name, blob in (slide.get("images") or {}).items():
                    safe_name = Path(str(name)).name
                    if safe_name:
                        (slide_dir / safe_name).write_bytes(blob)
                target = str(folder_path / f"slide-{index + 1}.pdf")
                _story_pdf(
                    str(slide.get("html") or "<html><body></body></html>"),
                    target,
                    width=width,
                    height=height,
                    margin=0,
                    archive_dir=str(slide_dir),
                    title=title,
                    author=author,
                )
                rendered.append(target)

            out = fitz.open()
            try:
                keep_size = str(page_size or "auto").lower() == "auto" and orientation == "auto"
                for index, slide_path in enumerate(rendered):
                    with fitz.open(slide_path) as slide_doc:
                        if keep_size:
                            out.insert_pdf(slide_doc)
                            continue
                        width = float(slides[index].get("width") or 720.0)
                        height = float(slides[index].get("height") or 540.0)
                        target_w, target_h = _page_dimensions(
                            page_size if str(page_size).lower() != "auto" else (width, height),
                            orientation,
                        )
                        page = out.new_page(width=target_w, height=target_h)
                        inset = 18.0
                        box = fitz.Rect(inset, inset, target_w - inset, target_h - inset)
                        scale = min(box.width / max(width, 1), box.height / max(height, 1))
                        draw_w = width * scale
                        draw_h = height * scale
                        x0 = box.x0 + (box.width - draw_w) / 2
                        y0 = box.y0 + (box.height - draw_h) / 2
                        page.show_pdf_page(
                            fitz.Rect(x0, y0, x0 + draw_w, y0 + draw_h), slide_doc, 0
                        )
                if out.page_count == 0:
                    raise PdfOperationError("The presentation produced no pages.")
                out.set_metadata(
                    {
                        "title": title or "",
                        "author": author or "",
                        "creator": "PDF Studio",
                        "producer": "PDF Studio import",
                    }
                )
                PdfEngineDocument._write_atomic(out, output)
            finally:
                out.close()
    except PdfError:
        raise
    except Exception as exc:  # noqa: BLE001 - Story/pptx mixed errors
        raise PdfOperationError(f"Could not render the presentation: {exc}") from exc
    if progress is not None:
        progress("Presentation PDF written", len(slides), len(slides))
    return output


def office_to_pdf(path: str, output_dir: str) -> str:
    """Convert an office document with a local LibreOffice installation."""
    import shutil
    import subprocess

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise PdfOperationError(
            "LibreOffice was not found. Install LibreOffice to convert Office documents."
        )
    before = set(Path(output_dir).glob("*.pdf"))
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", output_dir, path],
            capture_output=True,
            text=True,
            timeout=300,
        )
    except Exception as exc:
        raise PdfOperationError(f"Conversion failed: {exc}") from exc
    if proc.returncode != 0:
        raise PdfOperationError(proc.stderr.strip() or "LibreOffice could not convert this file.")
    produced = set(Path(output_dir).glob("*.pdf")) - before
    if not produced:
        candidate = Path(output_dir) / (Path(path).stem + ".pdf")
        if candidate.exists():
            return str(candidate)
        raise PdfOperationError("LibreOffice did not produce a PDF.")
    return str(sorted(produced, key=lambda p: p.stat().st_mtime)[-1])


def image_dimensions(path: str) -> tuple[int, int]:
    try:
        with fitz.open(path) as doc:
            r = doc[0].rect
            return int(r.width), int(r.height)
    except Exception:
        return (0, 0)

