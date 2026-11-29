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

"""Plain domain types shared between the engine, services, and UI."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TextChar:
    text: str
    bbox: tuple[float, float, float, float]
    line: int


@dataclass(frozen=True)
class TextPage:
    chars: tuple[TextChar, ...]
    width: float
    height: float


@dataclass(frozen=True)
class OutlineItem:
    level: int
    title: str
    page: int  # zero-based; -1 when the destination is not a page
    destination: str = ""


@dataclass(frozen=True)
class AnnotationInfo:
    xref: int
    page: int
    type_id: int
    type_name: str
    rect: tuple[float, float, float, float]
    content: str = ""
    author: str = ""
    subject: str = ""
    color: tuple[float, float, float] | None = None
    opacity: float = 1.0
    created: str = ""
    modified: str = ""

    @property
    def key(self) -> str:
        return f"{self.page}:{self.xref}"

    @property
    def icon_name(self) -> str:
        name = self.type_name.lower()
        if "highlight" in name:
            return "highlighter"
        if "underline" in name:
            return "underline"
        if "strike" in name:
            return "strikethrough"
        if "ink" in name:
            return "pen-tool"
        if "text" == name or "note" in name or "comment" in name:
            return "sticky-note"
        if "square" in name or "rect" in name or "circle" in name:
            return "square"
        if "stamp" in name:
            return "stamp"
        if "free" in name:
            return "type"
        if "file" in name:
            return "paperclip"
        return "message-square"


@dataclass(frozen=True)
class FormFieldInfo:
    page: int
    name: str
    label: str
    field_type: str
    value: object
    rect: tuple[float, float, float, float]
    choices: tuple[str, ...] = ()
    read_only: bool = False
    required: bool = False
    multiline: bool = False
    is_signature: bool = False

    @property
    def key(self) -> str:
        return f"{self.page}:{self.name}"


@dataclass(frozen=True)
class AttachmentInfo:
    index: int
    name: str
    size: int
    description: str = ""


@dataclass(frozen=True)
class Metadata:
    title: str = ""
    author: str = ""
    subject: str = ""
    keywords: str = ""
    creator: str = ""
    producer: str = ""
    creation_date: str = ""
    mod_date: str = ""
    format: str = "PDF"

    def as_dict(self) -> dict:
        return {
            "title": self.title,
            "author": self.author,
            "subject": self.subject,
            "keywords": self.keywords,
            "creator": self.creator,
            "producer": self.producer,
            "creationDate": self.creation_date,
            "modDate": self.mod_date,
        }


# A page needs a text layer with at least this many characters to be
# considered searchable. A scanner that stamps a page number into the image
# produces a page with a handful of characters, and that page is still a scan.
TEXT_LAYER_MIN_CHARS = 40

# PDF permission bits as used by the PDF specification and PyMuPDF.
PDF_PERM_PRINT = 4
PDF_PERM_MODIFY = 8
PDF_PERM_COPY = 16
PDF_PERM_ANNOTATE = 32
PDF_PERM_FORM = 256
PDF_PERM_ACCESSIBILITY = 512
PDF_PERM_ASSEMBLE = 1024
PDF_PERM_PRINT_HQ = 2048
PDF_PERM_ALL = (
    PDF_PERM_PRINT
    | PDF_PERM_MODIFY
    | PDF_PERM_COPY
    | PDF_PERM_ANNOTATE
    | PDF_PERM_FORM
    | PDF_PERM_ACCESSIBILITY
    | PDF_PERM_ASSEMBLE
    | PDF_PERM_PRINT_HQ
)


@dataclass(frozen=True)
class PdfSecurityInfo:
    """Plain description of a PDF's encryption and permission state.

    ``permissions`` follows the PDF bit field. An unencrypted document reports
    all bits set, and an authenticated owner password also reports all bits.
    """

    encrypted: bool = False
    password_required: bool = False
    encryption: str = ""
    permissions: int = -1

    @property
    def restricted(self) -> bool:
        return self.encrypted and (self.permissions & PDF_PERM_ALL) != PDF_PERM_ALL

    @property
    def label(self) -> str:
        if not self.encrypted:
            return "None"
        if self.password_required:
            return "Password required"
        if self.restricted:
            return "Permissions restricted"
        return "Encrypted"

    def allows(self, permission: int) -> bool:
        if not self.encrypted:
            return True
        return bool(self.permissions & permission)


@dataclass(frozen=True)
class LinkInfo:
    rect: tuple[float, float, float, float]
    uri: str = ""
    page: int = -1


@dataclass(frozen=True)
class RenderedPage:
    width: int
    height: int
    stride: int
    samples: bytes


@dataclass(frozen=True)
class OcrLine:
    """One recognised line in normalised displayed-page coordinates."""

    text: str
    rect: tuple[float, float, float, float]
    confidence: float = 0.0


@dataclass(frozen=True)
class OcrRegion:
    """A recognised region mapped back onto a page, in unrotated page points.

    ``rect`` is the region the OCR engine matched in the rendered page image.
    ``source`` records where the pixels came from, so a later text edit can
    correct the visible scan instead of only the invisible text layer.
    """

    text: str
    rect: tuple[float, float, float, float]
    confidence: float = 0.0
    source: str = "image"


@dataclass(frozen=True)
class PageImageInfo:
    """What a page is made of, used to decide whether OCR is needed.

    ``coverage`` is the fraction of the page area covered by raster images.
    A page with a large image and almost no extractable text is a scan and
    needs OCR; a page with real text does not.
    """

    image_count: int = 0
    coverage: float = 0.0
    text_chars: int = 0
    has_text: bool = False
    scanned: bool = False

    @property
    def needs_ocr(self) -> bool:
        """True when the page is image-based and has no usable text layer.

        "Usable" is judged by character count, not by the mere presence of
        characters. A scanner that stamps a page number or a date into the
        image produces a page with a handful of characters, and that page is
        still a scan that needs recognising.
        """
        return self.scanned and self.text_chars < TEXT_LAYER_MIN_CHARS


@dataclass(frozen=True)
class TextSpanInfo:
    """One editable text span on a page, in unrotated page coordinates."""

    text: str
    rect: tuple[float, float, float, float]
    origin: tuple[float, float]
    font: str
    size: float
    color: tuple[float, float, float]
    raw_font: str = ""


@dataclass(frozen=True)
class SearchMatch:
    page: int
    rects: tuple[tuple[float, float, float, float], ...]
    snippet: str = ""
    index: int = 0


@dataclass
class DocumentStats:
    page_count: int
    file_size: int
    encrypted: bool
    signed: bool
    form_fields: int
    annotations: int
    attachments: int
    pdf_version: str
    page_size: tuple[float, float]
    metadata: Metadata = field(default_factory=Metadata)


#: Annotation type names, keyed by the type id PyMuPDF reports.
#:
#: The ids are PyMuPDF's own numbering (``Annot.type``), not the numbering
#: used by the PDF specification.  The two differ: PyMuPDF reports ink
#: drawings as 15 and stamps as 13, where the specification uses 14 and 12.
#: Mapping the wrong ids makes ink drawings look like popups and stamps look
#: like carets, so the table follows PyMuPDF.
ANNOTATION_TYPE_NAMES = {
    0: "Note",
    1: "Link",
    2: "FreeText",
    3: "Line",
    4: "Square",
    5: "Circle",
    6: "Polygon",
    7: "PolyLine",
    8: "Highlight",
    9: "Underline",
    10: "Squiggly",
    11: "StrikeOut",
    12: "Caret",
    13: "Stamp",
    14: "Redact",
    15: "Ink",
    16: "FileAttachment",
    17: "Sound",
    18: "Movie",
    19: "Widget",
    20: "Screen",
    21: "PrinterMark",
    22: "TrapNet",
    23: "Watermark",
    24: "3D",
    25: "PolyLine",
}
