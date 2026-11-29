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

"""Import Word, Excel, PowerPoint, text, HTML and images as PDF.

The import path prefers a local LibreOffice installation for Office formats
because it has the best layout fidelity. When LibreOffice is unavailable (or
the caller asks for the built-in engine), modern Office files are laid out
locally with python-docx, openpyxl and python-pptx. Legacy binary formats
(.doc, .xls, .ppt, .odt, .ods, .odp, .rtf) still need LibreOffice.

All work happens outside the UI thread and writes to a temporary file first, so
a failed batch cannot leave half-written outputs behind.
"""

from __future__ import annotations

import csv
import datetime as _datetime
import html as _html
import io
import re
import shutil
import tempfile
from pathlib import Path
from typing import Sequence

from pdf_studio.core.errors import PdfOperationError
from pdf_studio.engines.pymupdf_engine import (
    html_to_pdf,
    images_to_pdf,
    merge_files,
    office_to_pdf,
    slides_to_pdf,
)

IMAGE_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".jpe",
    ".tif",
    ".tiff",
    ".bmp",
    ".gif",
    ".webp",
}
TEXT_SUFFIXES = {".txt", ".text", ".md", ".markdown", ".csv", ".tsv"}
HTML_SUFFIXES = {".html", ".htm", ".xhtml"}
MODERN_OFFICE_SUFFIXES = {".docx", ".xlsx", ".pptx"}
LEGACY_OFFICE_SUFFIXES = {
    ".doc",
    ".odt",
    ".rtf",
    ".xls",
    ".ods",
    ".ppt",
    ".odp",
}
OFFICE_SUFFIXES = MODERN_OFFICE_SUFFIXES | LEGACY_OFFICE_SUFFIXES
SUPPORTED_IMPORT_SUFFIXES = (
    OFFICE_SUFFIXES | TEXT_SUFFIXES | HTML_SUFFIXES | IMAGE_SUFFIXES
)

IMPORT_FILTER = (
    "Documents and images ("
    "*.docx *.doc *.odt *.rtf "
    "*.xlsx *.xls *.ods "
    "*.pptx *.ppt *.odp "
    "*.txt *.md *.csv *.tsv *.html *.htm *.xhtml "
    "*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp"
    ");;Office documents (*.docx *.doc *.odt *.rtf *.xlsx *.xls *.ods *.pptx *.ppt *.odp)"
    ";;Text and web (*.txt *.md *.csv *.tsv *.html *.htm *.xhtml)"
    ";;Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.gif *.webp)"
    ";;All files (*)"
)

_MAX_SHEET_ROWS = 8000
_MAX_SHEET_COLUMNS = 100


def libreoffice_available() -> bool:
    return bool(shutil.which("soffice") or shutil.which("libreoffice"))


def import_capabilities() -> dict[str, object]:
    """Describe the available import engines for the import dialog."""
    return {
        "libreoffice": libreoffice_available(),
        "native_office": True,
        "legacy_requires_libreoffice": not libreoffice_available(),
        "formats": sorted(SUPPORTED_IMPORT_SUFFIXES),
    }


def can_import(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_IMPORT_SUFFIXES


def _progress(progress, message: str, done: int, total: int) -> None:
    if progress is not None:
        progress(message, done, max(1, total))


def _require_source(path: Path) -> None:
    if not path.exists():
        raise PdfOperationError(f"{path.name} no longer exists.")
    if not path.is_file():
        raise PdfOperationError(f"{path.name} is not a file.")
    if path.suffix.lower() not in SUPPORTED_IMPORT_SUFFIXES:
        raise PdfOperationError(
            f"{path.suffix or 'This file type'} cannot be imported. "
            "Choose Word, Excel, PowerPoint, text, HTML or an image."
        )


def _safe_stem(path: Path) -> str:
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", path.stem).strip()
    return stem or "Imported document"


def _unique_target(folder: Path, stem: str, used: set[str]) -> Path:
    candidate = folder / f"{stem}.pdf"
    suffix = 2
    while candidate.exists() or candidate.name.casefold() in used:
        candidate = folder / f"{stem} ({suffix}).pdf"
        suffix += 1
    used.add(candidate.name.casefold())
    return candidate


def _image_asset(blob: bytes, extension: str) -> tuple[str, bytes] | None:
    """Return a Story-friendly image name and bytes.

    Office files can embed EMF/WMF/SVG images that MuPDF cannot place directly.
    Raster formats are normalised to PNG with Pillow; unsupported vector images
    are skipped rather than failing the whole import.
    """
    suffix = str(extension or ".png").lower().lstrip(".")
    if suffix in ("png", "jpg", "jpeg", "gif", "bmp", "webp"):
        return suffix, blob
    try:
        from PIL import Image

        with Image.open(io.BytesIO(blob)) as image:
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA")
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            return "png", buffer.getvalue()
    except Exception:
        return None


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _markdown_to_html(text: str) -> str:
    """Small, dependency-free Markdown renderer for common documents."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    paragraph: list[str] = []
    in_code = False
    code_lines: list[str] = []
    list_open = False

    def inline(value: str) -> str:
        escaped = _html.escape(value)
        escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
        escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
        escaped = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", escaped)
        escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
        escaped = re.sub(r"(?<!_)_([^_]+)_(?!_)", r"<em>\1</em>", escaped)
        escaped = re.sub(
            r"\[([^\]]+)\]\(([^)]+)\)",
            r'<a href="\2">\1</a>',
            escaped,
        )
        return escaped

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            out.append("<p>" + inline(" ".join(paragraph)) + "</p>")
            paragraph = []

    def close_list() -> None:
        nonlocal list_open
        if list_open:
            out.append("</ul>")
            list_open = False

    for line in lines:
        if line.strip().startswith("```"):
            if in_code:
                out.append("<pre>" + _html.escape("\n".join(code_lines)) + "</pre>")
                code_lines = []
                in_code = False
            else:
                flush_paragraph()
                close_list()
                in_code = True
            continue
        if in_code:
            code_lines.append(line)
            continue
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            close_list()
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", stripped)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            out.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
            continue
        bullet = re.match(r"^[-*+]\s+(.*)$", stripped)
        numbered = re.match(r"^\d+[.)]\s+(.*)$", stripped)
        if bullet or numbered:
            flush_paragraph()
            if not list_open:
                out.append("<ul>")
                list_open = True
            out.append("<li>" + inline((bullet or numbered).group(1)) + "</li>")
            continue
        if stripped.startswith(">"):
            flush_paragraph()
            close_list()
            out.append("<blockquote>" + inline(stripped.lstrip("> ")) + "</blockquote>")
            continue
        close_list()
        paragraph.append(stripped)
    flush_paragraph()
    close_list()
    if in_code:
        out.append("<pre>" + _html.escape("\n".join(code_lines)) + "</pre>")
    return "\n".join(out) or "<p></p>"


def _csv_to_html(text: str) -> str:
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except Exception:
        delimiter = "\t" if "\t" in sample.splitlines()[0] else ","
    rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
    if not rows:
        return "<p>The file was empty.</p>"
    width = max((len(row) for row in rows), default=0)

    def cells_for(row: list[str], tag: str) -> str:
        cells = list(row) + [""] * (width - len(row))
        return "<tr>" + "".join(
            f"<{tag}>{_html.escape(cell)}</{tag}>" for cell in cells
        ) + "</tr>"

    pieces = ["<table>", "<thead>", cells_for(rows[0], "th"), "</thead>", "<tbody>"]
    for row in rows[1:]:
        pieces.append(cells_for(row, "td"))
    pieces.append("</tbody></table>")
    return "".join(pieces)


def _text_document_html(path: Path, text: str) -> str:
    suffix = path.suffix.lower()
    if suffix == ".csv" or suffix == ".tsv":
        return _csv_to_html(text)
    if suffix in (".md", ".markdown"):
        return _markdown_to_html(text)
    return "<pre>" + _html.escape(text) + "</pre>"


# ------------------------------------------------------------------------- DOCX
def _docx_run_html(run, document, archive_folder: Path, image_counter: list[int]) -> str:
    pieces: list[str] = []
    text = run.text or ""
    if text:
        value = _html.escape(text)
        if run.bold:
            value = f"<strong>{value}</strong>"
        if run.italic:
            value = f"<em>{value}</em>"
        if run.underline:
            value = f"<u>{value}</u>"
        if getattr(run.font, "strike", False):
            value = f"<s>{value}</s>"
        styles: list[str] = []
        try:
            if run.font.size is not None:
                styles.append(f"font-size:{run.font.size.pt:.1f}pt")
        except Exception:
            pass
        try:
            color = run.font.color
            if color is not None and color.rgb is not None:
                styles.append(f"color:#{color.rgb}")
        except Exception:
            pass
        if styles:
            value = f'<span style="{";".join(styles)}">{value}</span>'
        pieces.append(value)

    try:
        from docx.oxml.ns import qn
    except Exception:
        return "".join(pieces)

    for blip in run._element.iter(qn("a:blip")):
        rel_id = blip.get(qn("r:embed")) or blip.get(qn("r:link"))
        if not rel_id:
            continue
        try:
            part = document.part.related_parts[rel_id]
            blob = part.blob
            extension = Path(str(part.partname)).suffix.lower() or ".png"
        except Exception:
            continue
        asset = _image_asset(blob, extension)
        if asset is None:
            continue
        asset_ext, asset_blob = asset
        image_counter[0] += 1
        name = f"docx-image-{image_counter[0]}.{asset_ext}"
        try:
            (archive_folder / name).write_bytes(asset_blob)
        except OSError:
            continue
        pieces.append(
            f'<img src="{name}" style="max-width:100%;height:auto;margin:4pt 0;">'
        )
    return "".join(pieces)


def _docx_to_html(path: Path, archive_folder: Path) -> tuple[str, str, str, tuple[float, float] | None]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = Document(str(path))
    pieces: list[str] = []
    image_counter = [0]

    def add_paragraph(paragraph: Paragraph) -> None:
        style = (paragraph.style.name if paragraph.style is not None else "") or ""
        lowered = style.lower()
        content = "".join(
            _docx_run_html(run, document, archive_folder, image_counter)
            for run in paragraph.runs
        )
        if not content:
            content = _html.escape(paragraph.text or "")
        if not content.strip():
            return
        alignment = ""
        try:
            if paragraph.alignment is not None:
                alignment = f"text-align:{str(paragraph.alignment).split('.')[-1].lower()};"
        except Exception:
            alignment = ""
        if lowered.startswith("title"):
            pieces.append(f'<h1 style="{alignment}">{content}</h1>')
            return
        heading = re.match(r"heading\s*(\d+)", lowered)
        if heading:
            level = max(1, min(4, int(heading.group(1))))
            pieces.append(f"<h{level}>{content}</h{level}>")
            return
        if lowered.startswith("list bullet"):
            pieces.append(f'<p style="margin-left:18pt;{alignment}">• {content}</p>')
            return
        if lowered.startswith("list number"):
            pieces.append(f'<p style="margin-left:18pt;{alignment}">• {content}</p>')
            return
        if lowered.startswith("quote"):
            pieces.append(f"<blockquote>{content}</blockquote>")
            return
        pieces.append(f'<p style="{alignment}">{content}</p>')

    def add_table(table: Table) -> None:
        rows: list[str] = []
        for row in table.rows:
            cells: list[str] = []
            for cell in row.cells:
                body = "<br>".join(
                    _html.escape(paragraph.text)
                    for paragraph in cell.paragraphs
                    if paragraph.text.strip()
                )
                cells.append(f"<td>{body}</td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        if rows:
            pieces.append("<table>" + "".join(rows) + "</table>")

    for child in document.element.body.iterchildren():
        tag = str(child.tag)
        if tag.endswith("}p"):
            add_paragraph(Paragraph(child, document))
        elif tag.endswith("}tbl"):
            add_table(Table(child, document))

    size: tuple[float, float] | None = None
    try:
        section = document.sections[0]
        if section.page_width and section.page_height:
            size = (float(section.page_width.pt), float(section.page_height.pt))
    except Exception:
        size = None
    title = ""
    author = ""
    try:
        title = document.core_properties.title or ""
        author = document.core_properties.author or ""
    except Exception:
        pass
    return "\n".join(pieces) or "<p></p>", title, author, size


# ------------------------------------------------------------------------- XLSX
def _excel_cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (_datetime.datetime, _datetime.date, _datetime.time)):
        return value.isoformat(sep=" ") if isinstance(value, _datetime.datetime) else value.isoformat()
    return str(value)


def _xlsx_to_html(path: Path) -> tuple[str, str, str, str]:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    workbook = load_workbook(str(path), data_only=True, read_only=False)
    pieces: list[str] = []
    titles: list[str] = []
    visible_index = 0
    for worksheet in workbook.worksheets:
        if worksheet.sheet_state != "visible":
            continue
        titles.append(worksheet.title)
        if visible_index:
            pieces.append('<div style="page-break-before:always;"></div>')
        visible_index += 1
        pieces.append(f'<div class="sheet-title">{_html.escape(worksheet.title)}</div>')
        max_row = min(worksheet.max_row or 0, _MAX_SHEET_ROWS)
        max_col = min(worksheet.max_column or 0, _MAX_SHEET_COLUMNS)
        if max_row == 0 or max_col == 0:
            pieces.append("<p>This sheet is empty.</p>")
            continue
        merged = {}
        hidden = set()
        try:
            for cell_range in worksheet.merged_cells.ranges:
                top = (cell_range.min_row, cell_range.min_col)
                merged[top] = (
                    cell_range.max_row - cell_range.min_row + 1,
                    cell_range.max_col - cell_range.min_col + 1,
                )
                for row in range(cell_range.min_row, cell_range.max_row + 1):
                    for col in range(cell_range.min_col, cell_range.max_col + 1):
                        if (row, col) != top:
                            hidden.add((row, col))
        except Exception:
            merged = {}
            hidden = set()

        pieces.append("<table>")
        widths: list[str] = ["<colgroup>"]
        for column in range(1, max_col + 1):
            dimension = worksheet.column_dimensions.get(get_column_letter(column))
            width = float(dimension.width) if dimension and dimension.width else 12.0
            widths.append(f'<col style="width:{max(6.0, min(60.0, width)) * 7.0:.1f}pt">')
        widths.append("</colgroup>")
        pieces.extend(widths)
        for row_index in range(1, max_row + 1):
            row_pieces: list[str] = []
            for col_index in range(1, max_col + 1):
                if (row_index, col_index) in hidden:
                    continue
                cell = worksheet.cell(row=row_index, column=col_index)
                value = _html.escape(_excel_cell_text(cell.value)).replace("\n", "<br>")
                attrs: list[str] = []
                span = merged.get((row_index, col_index))
                if span:
                    if span[1] > 1:
                        attrs.append(f'colspan="{span[1]}"')
                    if span[0] > 1:
                        attrs.append(f'rowspan="{span[0]}"')
                styles: list[str] = []
                try:
                    if cell.font is not None and cell.font.bold:
                        styles.append("font-weight:bold")
                except Exception:
                    pass
                try:
                    fill = cell.fill
                    if fill is not None and fill.fill_type == "solid":
                        color = fill.fgColor.rgb
                        if isinstance(color, str) and len(color) == 8:
                            styles.append(f"background:#{color[-6:]}")
                except Exception:
                    pass
                if styles:
                    attrs.append(f'style="{";".join(styles)}"')
                attr_text = (" " + " ".join(attrs)) if attrs else ""
                row_pieces.append(f"<td{attr_text}>{value}</td>")
            pieces.append("<tr>" + "".join(row_pieces) + "</tr>")
        pieces.append("</table>")
        if (worksheet.max_row or 0) > max_row or (worksheet.max_column or 0) > max_col:
            pieces.append(
                f'<p class="note">Only the first {max_row} rows and {max_col} '
                "columns of this sheet were imported.</p>"
            )
    title = ""
    author = ""
    try:
        title = workbook.properties.title or ""
        author = workbook.properties.creator or ""
    except Exception:
        pass
    if not pieces:
        pieces.append("<p>The workbook has no visible worksheets.</p>")
    label = ", ".join(titles[:4]) if titles else "Workbook"
    return "\n".join(pieces), title or label, author, "landscape"


# ------------------------------------------------------------------------- PPTX
def _pptx_color(value) -> str | None:
    try:
        if value is None:
            return None
        rgb = value.rgb
        if rgb is None:
            return None
        text = str(rgb)
        if len(text) >= 6:
            return "#" + text[-6:]
    except Exception:
        return None
    return None


def _pptx_fill_css(shape) -> str:
    try:
        fill = shape.fill
        if fill is not None and fill.type is not None and "SOLID" in str(fill.type):
            color = _pptx_color(fill.fore_color)
            if color:
                return f"background:{color};"
    except Exception:
        pass
    return "background:transparent;"


def _pptx_line_css(shape) -> str:
    try:
        line = shape.line
        if line is None or line.fill is None or line.fill.type is None:
            return ""
        if "SOLID" not in str(line.fill.type):
            return ""
        color = _pptx_color(line.color)
        if not color:
            return ""
        width = 1.0
        try:
            if line.width is not None:
                width = max(0.5, float(line.width.pt))
        except Exception:
            pass
        return f"border:{width:.2f}pt solid {color};"
    except Exception:
        return ""


def _pptx_run_html(run) -> str:
    text = run.text or ""
    if not text:
        return ""
    value = _html.escape(text)
    styles: list[str] = []
    try:
        font = run.font
        if font is not None:
            if font.bold:
                styles.append("font-weight:bold")
            if font.italic:
                styles.append("font-style:italic")
            if font.underline:
                styles.append("text-decoration:underline")
            if font.size is not None:
                styles.append(f"font-size:{float(font.size.pt):.1f}pt")
            color = _pptx_color(font.color)
            if color:
                styles.append(f"color:{color}")
    except Exception:
        pass
    if styles:
        return f'<span style="{";".join(styles)}">{value}</span>'
    return value


def _pptx_text_html(text_frame) -> str:
    pieces: list[str] = []
    for paragraph in text_frame.paragraphs:
        text = "".join(_pptx_run_html(run) for run in paragraph.runs)
        if not text and paragraph.text:
            text = _html.escape(paragraph.text)
        if not text:
            continue
        align = "left"
        try:
            if paragraph.alignment is not None:
                align = str(paragraph.alignment).split(".")[-1].lower()
                if align not in ("left", "center", "right", "justify"):
                    align = "left"
        except Exception:
            pass
        indent = ""
        try:
            if paragraph.level:
                indent = f"margin-left:{min(6, int(paragraph.level)) * 14}pt;"
        except Exception:
            pass
        pieces.append(
            f'<p style="margin:0 0 3pt;text-align:{align};{indent}">{text}</p>'
        )
    return "".join(pieces)


def _pptx_table_html(table) -> str:
    rows: list[str] = []
    for row in table.rows:
        cells: list[str] = []
        for cell in row.cells:
            body = _html.escape(cell.text or "").replace("\n", "<br>")
            cells.append(f"<td>{body}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return "<table>" + "".join(rows) + "</table>"


def _pptx_slides(path: Path, progress=None) -> tuple[list[dict], str, str]:
    from pptx import Presentation

    presentation = Presentation(str(path))
    slide_width = float(presentation.slide_width.pt) if presentation.slide_width else 720.0
    slide_height = float(presentation.slide_height.pt) if presentation.slide_height else 540.0
    slides: list[dict] = []
    total = len(presentation.slides)
    for slide_index, slide in enumerate(presentation.slides):
        _progress(progress, "Reading slides", slide_index, total)
        images: dict[str, bytes] = {}
        background = "#ffffff"
        try:
            fill = slide.background.fill
            if fill is not None and fill.type is not None and "SOLID" in str(fill.type):
                color = _pptx_color(fill.fore_color)
                if color:
                    background = color
        except Exception:
            pass
        pieces = [
            f'<div class="slide" style="width:{slide_width:.2f}pt;'
            f'height:{slide_height:.2f}pt;background:{background};">'
        ]
        image_index = 0
        for shape in slide.shapes:
            try:
                left = float(shape.left.pt) if shape.left is not None else 0.0
                top = float(shape.top.pt) if shape.top is not None else 0.0
                width = float(shape.width.pt) if shape.width is not None else 0.0
                height = float(shape.height.pt) if shape.height is not None else 0.0
            except Exception:
                continue
            rect_style = (
                f"position:absolute;left:{left:.2f}pt;top:{top:.2f}pt;"
                f"width:{max(width, 1):.2f}pt;height:{max(height, 1):.2f}pt;"
            )
            image = None
            try:
                if getattr(shape, "image", None) is not None:
                    image = shape.image
            except Exception:
                image = None
            if image is not None:
                try:
                    asset = _image_asset(
                        image.blob, str(getattr(image, "ext", "png") or "png")
                    )
                except Exception:
                    asset = None
                if asset is None:
                    continue
                asset_ext, asset_blob = asset
                image_index += 1
                name = (
                    f"slide-{slide_index + 1}-image-{image_index}.{asset_ext}"
                )
                images[name] = asset_blob
                pieces.append(
                    f'<img src="{name}" style="{rect_style}object-fit:contain;">'
                )
                continue
            table = None
            try:
                if shape.has_table:
                    table = shape.table
            except Exception:
                table = None
            if table is not None:
                pieces.append(
                    f'<div style="{rect_style}overflow:hidden;">{_pptx_table_html(table)}</div>'
                )
                continue
            fill_css = _pptx_fill_css(shape)
            line_css = _pptx_line_css(shape)
            if getattr(shape, "has_chart", False):
                pieces.append(
                    f'<div style="{rect_style}{fill_css}{line_css}padding:6pt;'
                    'color:#666;font-size:9pt;">[Chart]</div>'
                )
                continue
            text = ""
            try:
                if shape.has_text_frame:
                    text = _pptx_text_html(shape.text_frame)
            except Exception:
                text = ""
            if text or fill_css != "background:transparent;" or line_css:
                padding = "4pt"
                try:
                    frame = shape.text_frame
                    padding = (
                        f"{max(0.0, float(frame.margin_top.pt)):.1f}pt "
                        f"{max(0.0, float(frame.margin_right.pt)):.1f}pt "
                        f"{max(0.0, float(frame.margin_bottom.pt)):.1f}pt "
                        f"{max(0.0, float(frame.margin_left.pt)):.1f}pt"
                    )
                except Exception:
                    pass
                pieces.append(
                    f'<div style="{rect_style}{fill_css}{line_css}'
                    f'padding:{padding};overflow:hidden;box-sizing:border-box;">'
                    f"{text}</div>"
                )
                continue
        pieces.append("</div>")
        slides.append(
            {
                "html": "<html><body>" + "".join(pieces) + "</body></html>",
                "width": slide_width,
                "height": slide_height,
                "images": images,
            }
        )
    title = ""
    author = ""
    try:
        title = presentation.core_properties.title or ""
        author = presentation.core_properties.author or ""
    except Exception:
        pass
    return slides, title, author


# ---------------------------------------------------------------- orchestration
def _convert_with_libreoffice(source: Path, target: Path, progress=None) -> None:
    if not libreoffice_available():
        raise PdfOperationError(
            f"{source.name} needs LibreOffice for this format. Install LibreOffice "
            "or save the file as DOCX, XLSX or PPTX and import it again."
        )
    _progress(progress, "Starting LibreOffice", 0, 1)
    with tempfile.TemporaryDirectory(prefix="pdfstudio-lo-import-") as folder:
        produced = office_to_pdf(str(source), folder)
        shutil.copyfile(produced, target)
    _progress(progress, "Office conversion complete", 1, 1)


def _convert_modern_office(
    source: Path,
    target: Path,
    page_size: str,
    orientation: str,
    progress=None,
) -> None:
    suffix = source.suffix.lower()
    if suffix == ".docx":
        with tempfile.TemporaryDirectory(prefix="pdfstudio-docx-") as folder:
            html_text, title, author, source_size = _docx_to_html(source, Path(folder))
            chosen_size: str | tuple[float, float] = (
                source_size if page_size == "auto" and source_size else "a4"
            )
            html_to_pdf(
                html_text,
                str(target),
                page_size=chosen_size,
                orientation=orientation,
                archive_dir=folder,
                title=title or source.stem,
                author=author,
                progress=progress,
            )
        return
    if suffix == ".xlsx":
        html_text, title, author, suggested = _xlsx_to_html(source)
        html_to_pdf(
            html_text,
            str(target),
            page_size="a4" if page_size == "auto" else page_size,
            orientation=suggested if orientation == "auto" else orientation,
            title=title or source.stem,
            author=author,
            progress=progress,
        )
        return
    if suffix == ".pptx":
        slides, title, author = _pptx_slides(source, progress=progress)
        slides_to_pdf(
            slides,
            str(target),
            page_size=page_size,
            orientation=orientation,
            title=title or source.stem,
            author=author,
            progress=progress,
        )
        return
    raise PdfOperationError(f"{source.suffix} is not a modern Office format.")


def _convert_file(
    source: Path,
    target: Path,
    *,
    page_size: str,
    orientation: str,
    engine: str,
    progress=None,
) -> None:
    suffix = source.suffix.lower()
    target.parent.mkdir(parents=True, exist_ok=True)
    if suffix in IMAGE_SUFFIXES:
        images_to_pdf(
            [str(source)],
            str(target),
            page_size=page_size if page_size in ("a4", "letter") else "fit",
            orientation=orientation,
        )
        _progress(progress, f"Placed {source.name}", 1, 1)
        return
    if suffix in HTML_SUFFIXES:
        html_to_pdf(
            _read_text(source),
            str(target),
            page_size="a4" if page_size == "auto" else page_size,
            orientation=orientation,
            archive_dir=str(source.parent),
            title=source.stem,
        )
        _progress(progress, f"Imported {source.name}", 1, 1)
        return
    if suffix in TEXT_SUFFIXES:
        html_to_pdf(
            _text_document_html(source, _read_text(source)),
            str(target),
            page_size="a4" if page_size == "auto" else page_size,
            orientation=orientation,
            title=source.stem,
        )
        _progress(progress, f"Imported {source.name}", 1, 1)
        return
    if suffix in LEGACY_OFFICE_SUFFIXES:
        _convert_with_libreoffice(source, target, progress)
        return
    if suffix in MODERN_OFFICE_SUFFIXES:
        if engine == "libreoffice":
            _convert_with_libreoffice(source, target, progress)
            return
        prefer_native = engine == "native" or (
            engine == "auto"
            and (page_size != "auto" or orientation != "auto")
        )
        if not prefer_native and libreoffice_available():
            _convert_with_libreoffice(source, target, progress)
        else:
            _convert_modern_office(
                source, target, page_size, orientation, progress
            )
        return
    raise PdfOperationError(f"{source.suffix or 'This file type'} cannot be imported.")


def import_to_pdf(
    paths: Sequence[str],
    *,
    output_path: str | None = None,
    output_dir: str | None = None,
    combine: bool = False,
    page_size: str = "auto",
    orientation: str = "auto",
    engine: str = "auto",
    progress=None,
) -> list[str]:
    """Convert imported documents to one or more PDF files.

    ``engine`` is ``auto`` (LibreOffice where available), ``libreoffice``, or
    ``native``. ``combine`` merges every source into ``output_path``. Without
    ``combine``, a single source uses ``output_path`` exactly; multiple sources
    are written into ``output_dir`` with collision-safe names.
    """
    sources = [Path(path).expanduser() for path in paths if str(path).strip()]
    if not sources:
        raise PdfOperationError("Choose at least one Word, Excel, PowerPoint, text or image file.")
    for source in sources:
        _require_source(source)
    if combine and not output_path:
        raise PdfOperationError("Choose a PDF file name for the combined import.")
    if len(sources) > 1 and not combine and not output_dir and output_path:
        raise PdfOperationError("Choose an output folder for multiple imports.")
    if engine not in ("auto", "libreoffice", "native"):
        raise PdfOperationError("Unknown import engine.")

    folder = Path(output_dir).expanduser() if output_dir else sources[0].parent
    folder.mkdir(parents=True, exist_ok=True)
    total = len(sources)
    created: list[str] = []
    with tempfile.TemporaryDirectory(prefix="pdfstudio-import-") as temp_root:
        temp_folder = Path(temp_root)
        staged: list[Path] = []
        for index, source in enumerate(sources):
            _progress(progress, f"Importing {source.name}", index, total)
            temp_target = temp_folder / f"import-{index + 1:03d}.pdf"
            _convert_file(
                source,
                temp_target,
                page_size=page_size,
                orientation=orientation,
                engine=engine,
                progress=progress,
            )
            staged.append(temp_target)

        if combine:
            final = Path(output_path).expanduser()
            final.parent.mkdir(parents=True, exist_ok=True)
            merge_files([str(path) for path in staged], str(final))
            created.append(str(final))
        elif len(sources) == 1 and output_path:
            final = Path(output_path).expanduser()
            final.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(staged[0], final)
            created.append(str(final))
        else:
            used: set[str] = set()
            for source, staged_path in zip(sources, staged):
                final = _unique_target(folder, _safe_stem(source), used)
                shutil.copyfile(staged_path, final)
                created.append(str(final))
    _progress(progress, "Import complete", total, total)
    return created


__all__ = [
    "IMPORT_FILTER",
    "LEGACY_OFFICE_SUFFIXES",
    "MODERN_OFFICE_SUFFIXES",
    "SUPPORTED_IMPORT_SUFFIXES",
    "can_import",
    "import_capabilities",
    "import_to_pdf",
    "libreoffice_available",
]
