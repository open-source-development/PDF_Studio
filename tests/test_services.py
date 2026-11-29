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

"""Comparison, conversion, and background-search services."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
import pytest

from pdf_studio.core.document import DocumentSession
from pdf_studio.core.errors import PdfError, PdfPasswordRequired
from pdf_studio.core.types import PDF_PERM_COPY, PDF_PERM_PRINT
from pdf_studio.services.compare import compare_documents
from pdf_studio.services.conversions import (
    compress_copy,
    create_pdf_from_images,
    decrypt_copy,
    export_page_images,
    export_text,
    inspect_pdf_security,
    libreoffice_available,
    merge_pdfs,
    ocr_pdf_copy,
    protect_copy,
    split_copy,
)
from pdf_studio.services.document_import import import_to_pdf
from pdf_studio.services.ocr import (
    ocr_available,
    ocr_engine_label,
    rapidocr_available,
    tesseract_available,
)
from pdf_studio.services.office_export import (
    pdf_to_docx,
    pdf_to_html,
    pdf_to_pptx,
    pdf_to_xlsx,
)
from pdf_studio.services.search import SearchController, SearchSource


# --------------------------------------------------------------------- compare
def test_compare_reports_changed_added_removed_and_unchanged_pages(samples_dir):
    left = (samples_dir / "compare-before.pdf").read_bytes()
    right = (samples_dir / "compare-after.pdf").read_bytes()

    result = compare_documents(left, right)

    assert (result.left_pages, result.right_pages) == (4, 3)
    assert [page.status for page in result.pages] == [
        "changed",
        "same",
        "changed",
        "left_only",
    ]
    assert result.changed_count == 2
    assert result.unchanged_count == 1
    assert result.removed_count == 1
    assert result.added_count == 0
    assert result.difference_count == 3
    assert result.identical is False
    assert result.truncated is False

    changed = result.pages[0]
    assert changed.text_changed
    assert changed.visual_changed
    assert changed.added_words == 3
    assert changed.removed_words == 3
    assert changed.left_preview and changed.right_preview
    assert any(kind == "del" for kind, _text in changed.left_segments)
    assert any(kind == "ins" for kind, _text in changed.right_segments)

    unchanged = result.pages[1]
    assert unchanged.text_changed is False
    assert unchanged.visual_changed is False
    assert unchanged.left_segments == unchanged.right_segments
    assert unchanged.left_preview is None

    removed = result.pages[3]
    assert removed.detail == "Page exists only in the first document"
    assert removed.right_preview is None
    assert removed.left_preview


def test_compare_identical_document(samples_dir):
    data = (samples_dir / "welcome.pdf").read_bytes()
    result = compare_documents(data, data)
    assert result.identical
    assert result.difference_count == 0
    assert result.comparable_pages == 5


def test_compare_truncation_reports_full_page_counts(samples_dir):
    left = (samples_dir / "compare-before.pdf").read_bytes()
    right = (samples_dir / "compare-after.pdf").read_bytes()
    result = compare_documents(left, right, max_pages=2)

    assert result.comparable_pages == 2
    assert result.left_pages == 4
    assert result.right_pages == 3
    assert result.max_pages == 2
    assert result.truncated
    assert result.identical is False


def test_compare_progress_and_invalid_input(samples_dir):
    progress: list[tuple[str, int, int]] = []
    left = (samples_dir / "compare-before.pdf").read_bytes()
    right = (samples_dir / "compare-after.pdf").read_bytes()
    result = compare_documents(left, right, progress=lambda *args: progress.append(args))
    assert result.comparable_pages == 4
    assert progress[0] == ("Comparing pages", 1, 4)
    assert progress[-1] == ("Comparing pages", 4, 4)

    with pytest.raises(PdfError):
        compare_documents(b"not a pdf", right)
    with pytest.raises(PdfError):
        compare_documents(b"", right)


def test_compare_reverse_marks_added_pages(samples_dir):
    left = (samples_dir / "compare-after.pdf").read_bytes()
    right = (samples_dir / "compare-before.pdf").read_bytes()
    result = compare_documents(left, right)
    assert result.added_count == 1
    assert result.removed_count == 0
    assert result.pages[-1].status == "right_only"


# ----------------------------------------------------------------- conversions
def test_export_text_contains_page_markers(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output = tmp_path / "welcome.txt"
    path = export_text(data, "welcome", str(output))
    assert path == str(output)
    text = output.read_text(encoding="utf-8")
    assert "===== Page 1 =====" in text
    assert "===== Page 5 =====" in text
    assert "A calmer place" in text


def test_export_page_images(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output_dir = tmp_path / "pages"
    progress: list[tuple[str, int, int]] = []
    files = export_page_images(
        data,
        "welcome",
        str(output_dir),
        fmt="png",
        dpi=72,
        progress=lambda *args: progress.append(args),
    )
    assert len(files) == 5
    assert all(Path(path).exists() and Path(path).stat().st_size > 0 for path in files)
    assert progress[-1] == ("Rendering pages", 5, 5)
    assert Path(files[0]).name == "welcome_page_001.png"


def test_split_copy(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output_dir = tmp_path / "parts"
    files = split_copy(data, [(0, 1), (2, 4)], str(output_dir), "chapter")
    assert len(files) == 2
    counts = []
    for path in files:
        session = DocumentSession.open(path)
        try:
            counts.append(session.page_count)
        finally:
            session.close()
    assert counts == [2, 3]


def test_compress_copy_preserves_page_count(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output = tmp_path / "welcome-compressed.pdf"
    before, after = compress_copy(data, str(output), preset="balanced")
    assert before == len(data)
    assert after > 0
    assert output.exists()
    session = DocumentSession.open(output)
    try:
        assert session.page_count == 5
    finally:
        session.close()


def test_protect_copy_encrypts_without_touching_the_source(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output = tmp_path / "protected-copy.pdf"
    protect_copy(data, str(output), user_password="open sesame", owner_password="owner secret")

    with pytest.raises(PdfPasswordRequired):
        DocumentSession.open(output)
    session = DocumentSession.open(output, password="open sesame")
    try:
        assert session.is_encrypted
        assert session.page_count == 5
    finally:
        session.close()


@pytest.mark.parametrize(
    ("method", "label"),
    [
        ("aes256", "256-bit AES"),
        ("aes128", "128-bit AES"),
        ("rc4-128", "128-bit RC4"),
    ],
)
def test_protect_copy_supports_selectable_encryption_methods(
    samples_dir, tmp_path, method, label
):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output = tmp_path / f"protected-{method}.pdf"
    protect_copy(
        data,
        str(output),
        user_password="open sesame",
        owner_password="owner secret",
        encryption=method,
    )

    info, pages = inspect_pdf_security(str(output), "open sesame")
    assert pages == 5
    assert info.encrypted
    assert info.password_required
    assert label in info.encryption


def test_protect_copy_separates_owner_and_opening_passwords(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output = tmp_path / "owner-separated.pdf"
    protect_copy(
        data,
        str(output),
        user_password="open sesame",
        owner_password="owner secret",
        permissions=PDF_PERM_PRINT,
    )

    user_info, _pages = inspect_pdf_security(str(output), "open sesame")
    owner_info, _pages = inspect_pdf_security(str(output), "owner secret")
    assert user_info.restricted
    assert user_info.allows(PDF_PERM_PRINT)
    assert not user_info.allows(PDF_PERM_COPY)
    assert not owner_info.restricted
    assert owner_info.allows(PDF_PERM_COPY)


def test_permission_only_copy_is_detected_and_can_be_unlocked(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    restricted = tmp_path / "restricted.pdf"
    protect_copy(
        data,
        str(restricted),
        user_password=None,
        owner_password="owner secret",
        permissions=PDF_PERM_PRINT,
    )

    info, pages = inspect_pdf_security(str(restricted))
    assert pages == 5
    assert info.encrypted
    assert not info.password_required
    assert info.restricted
    assert info.allows(PDF_PERM_PRINT)
    assert not info.allows(PDF_PERM_COPY)

    unlocked = tmp_path / "unlocked.pdf"
    decrypt_copy(str(restricted), str(unlocked))
    clean_info, clean_pages = inspect_pdf_security(str(unlocked))
    assert clean_pages == 5
    assert not clean_info.encrypted
    assert not clean_info.restricted
    socket = DocumentSession.open(unlocked)
    try:
        assert socket.page_count == 5
    finally:
        socket.close()


def test_decrypt_copy_requires_the_password_and_never_overwrites_source(
    samples_dir, tmp_path
):
    data = (samples_dir / "welcome.pdf").read_bytes()
    protected = tmp_path / "protected.pdf"
    protect_copy(
        data,
        str(protected),
        user_password="open sesame",
        owner_password="owner secret",
    )

    output = tmp_path / "should-not-exist.pdf"
    with pytest.raises(PdfPasswordRequired):
        decrypt_copy(str(protected), str(output))
    assert not output.exists()

    with pytest.raises(PdfError):
        decrypt_copy(str(protected), str(protected), password="open sesame")
    assert inspect_pdf_security(str(protected), "open sesame")[1] == 5


def test_import_native_office_text_and_batch_merge(tmp_path):
    from docx import Document as WordDocument
    from openpyxl import Workbook
    from pptx import Presentation

    docx_path = tmp_path / "report.docx"
    document = WordDocument()
    document.add_heading("Quarterly report", level=1)
    document.add_paragraph("Imported with the built-in converter.")
    document.save(docx_path)

    xlsx_path = tmp_path / "budget.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Budget"
    sheet.append(["Item", "Cost"])
    sheet.append(["Printing", 42])
    workbook.save(xlsx_path)

    pptx_path = tmp_path / "briefing.pptx"
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Project briefing"
    slide.placeholders[1].text = "Two imported slides"
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Next steps"
    slide.placeholders[1].text = "Review and approve"
    presentation.save(pptx_path)

    markdown_path = tmp_path / "notes.md"
    markdown_path.write_text("# Notes\n\n- one\n- two\n", encoding="utf-8")
    csv_path = tmp_path / "rows.csv"
    csv_path.write_text("Name,Value\nAlpha,1\nBeta,2\n", encoding="utf-8")

    outputs = import_to_pdf(
        [str(docx_path), str(xlsx_path), str(pptx_path), str(markdown_path), str(csv_path)],
        output_dir=str(tmp_path / "imported"),
        engine="native",
    )
    assert len(outputs) == 5
    assert all(Path(path).exists() for path in outputs)
    page_counts = []
    for path in outputs:
        session = DocumentSession.open(path)
        try:
            page_counts.append(session.page_count)
        finally:
            session.close()
    assert page_counts[2] == 2
    assert all(count >= 1 for count in page_counts)

    combined = tmp_path / "combined-import.pdf"
    created = import_to_pdf(
        [str(docx_path), str(xlsx_path)],
        output_path=str(combined),
        combine=True,
        engine="native",
    )
    assert created == [str(combined)]
    session = DocumentSession.open(combined)
    try:
        assert session.page_count == sum(page_counts[:2])
    finally:
        session.close()


def test_merge_pdfs_and_create_from_images(samples_dir, tmp_path):
    first = str(samples_dir / "compare-after.pdf")
    second = str(samples_dir / "project-form.pdf")
    output = tmp_path / "merged.pdf"
    count = merge_pdfs([first, second], str(output))
    assert count == 5
    assert output.exists()

    images = [
        str(samples_dir / "images" / "conversion-1.png"),
        str(samples_dir / "images" / "conversion-2.png"),
    ]
    image_output = tmp_path / "images.pdf"
    count = create_pdf_from_images(images, str(image_output), "a4")
    assert count == 2
    session = DocumentSession.open(image_output)
    try:
        assert session.page_count == 2
        assert session.page_size(0) == pytest.approx((595, 842))
    finally:
        session.close()


def test_bundled_ocr_engine_is_reported_and_selectable():
    assert rapidocr_available()
    assert ocr_available("rapidocr")
    assert ocr_engine_label("rapidocr") == "RapidOCR"
    tesseract_available()  # Must be a safe availability probe, not an import error.
    assert isinstance(ocr_engine_label("auto"), str)


def test_ocr_adds_a_searchable_invisible_layer(samples_dir, tmp_path):
    pytest.importorskip("rapidocr_onnxruntime", reason="Bundled OCR engine is not installed")
    source = samples_dir / "scan-without-text.pdf"
    output = tmp_path / "scan-with-text.pdf"
    with fitz.open(source) as document:
        before = document[0].get_pixmap(dpi=150).samples

    written, updated = ocr_pdf_copy(
        source.read_bytes(),
        str(output),
        language="eng",
        dpi=150,
        preference="rapidocr",
    )

    assert written == str(output)
    assert updated == 1
    assert output.exists()
    with fitz.open(output) as document:
        page = document[0]
        text = page.get_text()
        assert "Field notes" in text
        assert "site boundary before the survey" in text
        assert page.search_for("lower floor plan")
        assert page.get_pixmap(dpi=150).samples == before


def test_ocr_refuses_to_write_a_copy_when_every_page_has_text(samples_dir, tmp_path):
    output = tmp_path / "already-searchable-ocr.pdf"
    with pytest.raises(PdfError, match="already has a searchable text layer"):
        ocr_pdf_copy(
            (samples_dir / "welcome.pdf").read_bytes(),
            str(output),
            preference="rapidocr",
        )
    assert not output.exists()


def test_scan_sample_really_has_no_text_layer(samples_dir):
    """The image-only fixture must not contain vector header/footer text."""
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        assert session.page_count == 1
        assert session.page_text(0).strip() == ""
    finally:
        session.close()


def test_libreoffice_availability_is_reported_as_a_boolean():
    assert isinstance(libreoffice_available(), bool)


# ---------------------------------------------------------------------- search
def test_background_search_finds_matches_and_finishes(samples_dir, qtbot):
    controller = SearchController()
    pages: list[tuple[int, list]] = []
    controller.pageResults.connect(lambda page, matches: pages.append((page, matches)))

    with qtbot.waitSignal(controller.finished, timeout=15000) as blocker:
        controller.start(SearchSource(path=str(samples_dir / "project-form.pdf")), "Project")

    count = blocker.args[0]
    assert count >= 1
    assert sum(len(matches) for _page, matches in pages) == count
    assert any(page == 0 for page, _matches in pages)
    assert controller._thread is None


def test_search_cancel_stops_the_worker_promptly(samples_dir, qtbot):
    controller = SearchController()
    controller.start(SearchSource(path=str(samples_dir / "welcome.pdf")), "the")
    thread = controller._thread
    controller.cancel()
    assert controller._thread is None
    if thread is not None:
        assert not thread.isRunning()
    qtbot.wait(40)


def test_search_ignores_blank_queries_and_stale_generations(samples_dir, qtbot):
    controller = SearchController()
    controller.start(SearchSource(path=str(samples_dir / "welcome.pdf")), "   ")
    assert controller._thread is None

    received: list[tuple[int, list]] = []
    finished: list[int] = []
    controller.pageResults.connect(lambda page, matches: received.append((page, matches)))
    controller.finished.connect(finished.append)
    controller._on_page(controller._generation + 1, 0, [object()])
    controller._on_finished(controller._generation + 1, 99)
    assert received == []
    assert finished == []


def test_search_controller_handles_a_missing_source(qtbot):
    controller = SearchController()
    with qtbot.waitSignal(controller.failed, timeout=10000) as blocker:
        controller.start(SearchSource(path="/definitely/not/a/pdf.pdf"), "text")
    assert "open" in blocker.args[0].lower() or "PDF" in blocker.args[0]

# ---------------------------------------------------------------- Office export
def test_pdf_office_exports_create_real_files(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    progress: list[tuple[str, int, int]] = []

    docx_path = pdf_to_docx(
        data, str(tmp_path / "welcome.docx"), progress=lambda *args: progress.append(args)
    )
    assert Path(docx_path).exists()
    assert Path(docx_path).stat().st_size > 1000
    from docx import Document

    word = Document(docx_path)
    word_text = "\n".join(paragraph.text for paragraph in word.paragraphs)
    assert "Read" in word_text or "PDF Studio" in word_text

    xlsx_path = pdf_to_xlsx(data, str(tmp_path / "welcome.xlsx"))
    assert Path(xlsx_path).exists()
    from openpyxl import load_workbook

    workbook = load_workbook(xlsx_path)
    assert workbook.sheetnames
    assert any("Page" in name for name in workbook.sheetnames)

    pptx_path = pdf_to_pptx(data, str(tmp_path / "welcome.pptx"))
    assert Path(pptx_path).exists()
    from pptx import Presentation

    presentation = Presentation(pptx_path)
    assert len(presentation.slides) == 5
    assert presentation.slides[0].shapes
    assert progress


def test_pdf_to_html_preserves_page_text_and_layout(samples_dir, tmp_path):
    data = (samples_dir / "welcome.pdf").read_bytes()
    output = pdf_to_html(
        data,
        str(tmp_path / "welcome.html"),
        title="Welcome export",
    )

    path = Path(output)
    assert path.exists() and path.stat().st_size > 1000
    markup = path.read_text(encoding="utf-8")
    assert markup.startswith("<!doctype html>")
    assert "<title>Welcome export</title>" in markup
    assert "A calmer place" in markup
    assert 'class="pdf-page"' in markup
    assert 'data-page="5"' in markup
    assert "position:absolute" in markup


def test_page_tables_are_extracted_for_table_pages(samples_dir):
    from pdf_studio.engines.pymupdf_engine import PdfEngineDocument

    document = PdfEngineDocument(data=(samples_dir / "welcome.pdf").read_bytes())
    try:
        tables = document.page_tables(0)
        assert tables
        assert any("Read" in cell for row in tables[0] for cell in row)
        assert document.page_tables(1) == []
    finally:
        document.close()
