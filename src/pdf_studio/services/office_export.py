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

"""Local PDF-to-Office export workflows.

The UI takes an immutable PDF snapshot on the UI thread and hands it to these
functions through :class:`BackgroundTask`. Nothing here touches Qt.

The exports are intentionally explicit about their fidelity:

* Word uses ``pdf2docx`` to reconstruct paragraphs, tables, images and page
  layout. It is the path for true word-processor editing and reflow.
* Excel writes detected tables to worksheets, with a text fallback for pages
  that contain no ruled table.
* PowerPoint puts a high-resolution page image on each slide. This keeps the
  visual page exactly, but the slide text is not a native editable text frame.
"""

from __future__ import annotations

import html
import io
import re
import tempfile
from pathlib import Path

from pdf_studio.core.errors import PdfOperationError
from pdf_studio.engines.pymupdf_engine import PdfEngineDocument


def _require_output(path: str) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def _write_source(data: bytes, folder: str) -> Path:
    source = Path(folder) / "source.pdf"
    source.write_bytes(data)
    return source


def _report(progress, message: str, done: int, total: int) -> None:
    if progress is not None:
        progress(message, done, max(1, total))


def pdf_to_docx(
    data: bytes,
    output: str,
    *,
    progress=None,
) -> str:
    """Convert a PDF snapshot to a Word document with editable text."""
    target = _require_output(output)
    try:
        from pdf2docx import Converter
    except Exception as exc:  # noqa: BLE001 - optional dependency
        raise PdfOperationError(
            "PDF-to-Word needs the local pdf2docx package. "
            "Reinstall PDF Studio's export dependencies and try again."
        ) from exc

    _report(progress, "Preparing Word export", 0, 2)
    try:
        with tempfile.TemporaryDirectory(prefix="pdfstudio-word-") as folder:
            source = _write_source(data, folder)
            converter = Converter(str(source))
            try:
                converter.convert(str(target))
            finally:
                converter.close()
    except PdfOperationError:
        raise
    except Exception as exc:  # noqa: BLE001 - pdf2docx raises mixed errors
        raise PdfOperationError(f"Could not create the Word document: {exc}") from exc

    if not target.exists() or target.stat().st_size == 0:
        raise PdfOperationError("The Word export finished without writing a file.")
    _report(progress, "Word document created", 2, 2)
    return str(target)


def _safe_sheet_name(name: str, used: set[str]) -> str:
    cleaned = re.sub(r"[\[\]:*?/\\]", " ", name).strip() or "Sheet"
    cleaned = re.sub(r"\s+", " ", cleaned)[:31]
    candidate = cleaned
    suffix = 2
    while candidate.casefold() in used:
        tail = f" {suffix}"
        candidate = f"{cleaned[: max(1, 31 - len(tail))]}{tail}"
        suffix += 1
    used.add(candidate.casefold())
    return candidate


def _write_rows(worksheet, rows: list[list[str]]) -> None:
    for row in rows:
        worksheet.append(list(row))


def _autosize_columns(worksheet, rows: list[list[str]]) -> None:
    try:
        from openpyxl.utils import get_column_letter
    except Exception:  # pragma: no cover - openpyxl is a required export dep
        return
    width_count = max((len(row) for row in rows), default=0)
    for index in range(1, width_count + 1):
        longest = 0
        for row in rows:
            if index <= len(row):
                longest = max(longest, len(str(row[index - 1])))
        worksheet.column_dimensions[get_column_letter(index)].width = min(
            60, max(10, longest + 2)
        )


def pdf_to_xlsx(
    data: bytes,
    output: str,
    *,
    progress=None,
) -> str:
    """Export detected tables (and a text fallback) to an Excel workbook."""
    target = _require_output(output)
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
    except Exception as exc:  # noqa: BLE001 - optional dependency
        raise PdfOperationError(
            "PDF-to-Excel needs the local openpyxl package. "
            "Reinstall PDF Studio's export dependencies and try again."
        ) from exc

    engine = PdfEngineDocument(data=data)
    workbook = Workbook()
    workbook.remove(workbook.active)
    used_names: set[str] = set()
    try:
        total = engine.page_count
        for page_index in range(total):
            _report(progress, "Reading tables", page_index, total)
            tables = engine.page_tables(page_index)
            if tables:
                for table_index, rows in enumerate(tables, start=1):
                    title = _safe_sheet_name(
                        f"Page {page_index + 1} Table {table_index}", used_names
                    )
                    worksheet = workbook.create_sheet(title)
                    _write_rows(worksheet, rows)
                    _autosize_columns(worksheet, rows)
                    if rows:
                        for cell in worksheet[1]:
                            cell.font = Font(bold=True)
            else:
                text = engine.page_text(page_index)
                lines = [line for line in text.splitlines() if line.strip()]
                title = _safe_sheet_name(f"Page {page_index + 1}", used_names)
                worksheet = workbook.create_sheet(title)
                if lines:
                    _write_rows(worksheet, [[line] for line in lines])
                    worksheet.column_dimensions["A"].width = 100
                else:
                    worksheet.append(["No extractable text on this page."])
                    worksheet.column_dimensions["A"].width = 40
        if not workbook.worksheets:
            worksheet = workbook.create_sheet("Document")
            worksheet.append(["The PDF did not contain extractable content."])
        _report(progress, "Writing Excel workbook", total, total)
        workbook.save(target)
    except PdfOperationError:
        raise
    except Exception as exc:  # noqa: BLE001 - openpyxl raises mixed errors
        raise PdfOperationError(f"Could not create the Excel workbook: {exc}") from exc
    finally:
        engine.close()

    if not target.exists() or target.stat().st_size == 0:
        raise PdfOperationError("The Excel export finished without writing a file.")
    _report(progress, "Excel workbook created", total, total)
    return str(target)


def pdf_to_pptx(
    data: bytes,
    output: str,
    *,
    dpi: int = 150,
    progress=None,
) -> str:
    """Export each PDF page as a full-slide image in a PowerPoint file."""
    target = _require_output(output)
    try:
        from pptx import Presentation
        from pptx.util import Pt
    except Exception as exc:  # noqa: BLE001 - optional dependency
        raise PdfOperationError(
            "PDF-to-PowerPoint needs the local python-pptx package. "
            "Reinstall PDF Studio's export dependencies and try again."
        ) from exc

    engine = PdfEngineDocument(data=data)
    presentation = Presentation()
    try:
        total = engine.page_count
        width_pt, height_pt = engine.page_size(0)
        presentation.slide_width = Pt(width_pt)
        presentation.slide_height = Pt(height_pt)
        blank_layout = presentation.slide_layouts[6]
        for page_index in range(total):
            _report(progress, "Rendering slides", page_index, total)
            image, _width, _height = engine.page_image_png(page_index, dpi=dpi)
            slide = presentation.slides.add_slide(blank_layout)
            picture = slide.shapes.add_picture(
                io.BytesIO(image),
                0,
                0,
                width=presentation.slide_width,
                height=presentation.slide_height,
            )
            try:
                picture._element.nvPicPr.cNvPr.set(  # noqa: SLF001 - OOXML alt text
                    "descr", f"PDF page {page_index + 1}"
                )
            except Exception:
                pass
        _report(progress, "Writing PowerPoint file", total, total)
        presentation.save(target)
    except PdfOperationError:
        raise
    except Exception as exc:  # noqa: BLE001 - python-pptx raises mixed errors
        raise PdfOperationError(f"Could not create the PowerPoint file: {exc}") from exc
    finally:
        engine.close()

    if not target.exists() or target.stat().st_size == 0:
        raise PdfOperationError("The PowerPoint export finished without writing a file.")
    _report(progress, "PowerPoint file created", total, total)
    return str(target)


def pdf_to_html(
    data: bytes,
    output: str,
    *,
    title: str = "",
    progress=None,
) -> str:
    """Export positioned, editable page text as a self-contained HTML file.

    PyMuPDF's HTML fragment preserves the page's text positions. Images are not
    embedded; this is a text-and-layout export, not a pixel-perfect web archive.
    """
    target = _require_output(output)
    engine = PdfEngineDocument(data=data)
    try:
        total = engine.page_count
        document_title = title or engine.metadata().title or target.stem
        pages: list[str] = []
        for page_index in range(total):
            _report(progress, "Converting pages to HTML", page_index, total)
            fragment = engine.page_html(page_index)
            pages.append(
                f'<section class="pdf-page" data-page="{page_index + 1}">'
                f"{fragment}</section>"
            )
        document = (
            "<!doctype html>\n"
            '<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f"<title>{html.escape(document_title)}</title>\n"
            "<style>\n"
            "body{margin:0;padding:24px 0;background:#f1f0ec;"
            "font-family:Arial,Helvetica,sans-serif;color:#1f1f1f;}\n"
            ".pdf-page{width:fit-content;margin:0 auto 24px;background:#fff;"
            "box-shadow:0 2px 14px rgba(0,0,0,.16);}\n"
            ".pdf-page>div{position:relative;}\n"
            ".pdf-page p{position:absolute;margin:0;}\n"
            "@media print{body{padding:0;background:#fff;}"
            ".pdf-page{margin:0;box-shadow:none;page-break-after:always;}"
            ".pdf-page:last-child{page-break-after:auto;}}\n"
            "</style>\n</head>\n<body>\n" + "\n".join(pages) + "\n</body>\n</html>\n"
        )
        target.write_text(document, encoding="utf-8")
        _report(progress, "HTML page created", total, total)
    except PdfOperationError:
        raise
    except Exception as exc:  # noqa: BLE001 - mixed file/engine errors
        raise PdfOperationError(f"Could not create the HTML file: {exc}") from exc
    finally:
        engine.close()

    if not target.exists() or target.stat().st_size == 0:
        raise PdfOperationError("The HTML export finished without writing a file.")
    return str(target)
