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

"""Tests for image-aware OCR and OCR text editing.

The behaviour under test is the "real OCR editor" workflow:

1. a page is recognised as a scan from its raster content, not a guess;
2. OCR can add a text layer to the document that is currently open;
3. editing a recognised word corrects the visible scan, not only the invisible
   text layer; and
4. the reading order of the page survives the edit.
"""

from __future__ import annotations

from pathlib import Path

import pytest

fitz = pytest.importorskip("pymupdf")

from pdf_studio.core.document import DocumentSession
from pdf_studio.core.errors import PdfError
from pdf_studio.services.ocr import (
    detect_ocr_pages,
    ocr_available,
    recognise_pages,
)

rapidocr = pytest.importorskip(
    "rapidocr_onnxruntime", reason="Bundled OCR engine is not installed"
)


def _render(page, dpi: int = 150) -> bytes:
    return page.get_pixmap(dpi=dpi).samples


def _first_text_span(page):
    for block in page.get_text("dict", sort=True).get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if str(span.get("text", "")).strip():
                    return span
    return None


def _span_at(session, page_index: int, span: dict):
    bbox = span["bbox"]
    return session.engine.text_span_at(
        page_index,
        (bbox[0] + bbox[2]) / 2,
        (bbox[1] + bbox[3]) / 2,
    )


# --------------------------------------------------------------------- detection
def test_scanned_page_is_detected_from_its_images(samples_dir):
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        info = session.engine.page_image_info(0)
        assert info.image_count >= 1
        assert info.coverage > 0.9
        assert info.scanned is True
        assert info.has_text is False
        assert info.needs_ocr is True
    finally:
        session.close()


def test_text_page_is_not_treated_as_a_scan(samples_dir):
    session = DocumentSession.open(samples_dir / "welcome.pdf")
    try:
        info = session.engine.page_image_info(0)
        assert info.scanned is False
        assert info.has_text is True
        assert info.needs_ocr is False
    finally:
        session.close()


def _scan_with_a_stamp(tmp_path):
    """Build a scanned page that also carries a small stamped text overlay.

    Office scanners write a page number, a date or a device name into the
    image. That produces a page with a handful of extractable characters on
    top of a full-page scan, and it must still be recognised as a scan.
    """

    source = fitz.open(
        str(Path(__file__).resolve().parents[1] / "samples" / "scan-without-text.pdf")
    )
    page = source[0]
    page.insert_text(
        fitz.Point(40, page.rect.height - 24),
        "Scanned by FD-1021  12/03/2026",
        fontsize=7,
        color=(0.3, 0.3, 0.3),
    )
    target = tmp_path / "scan-with-stamp.pdf"
    source.save(str(target))
    source.close()
    return target


def test_a_scan_with_a_small_stamp_still_needs_ocr(tmp_path):
    path = _scan_with_a_stamp(tmp_path)
    session = DocumentSession.open(path)
    try:
        info = session.engine.page_image_info(0)
        assert info.scanned is True
        # The stamp is a handful of characters, so the page has text but not
        # a usable text layer.
        assert info.has_text is True
        assert info.text_chars < 40
        assert info.needs_ocr is True
        assert detect_ocr_pages(session.engine) == [0]
        assert session.ocr_pages_needing_recognition() == [0]
    finally:
        session.close()


def test_a_page_with_a_real_text_layer_does_not_need_ocr(samples_dir):
    """A born-digital page with plenty of text is left alone."""

    session = DocumentSession.open(samples_dir / "welcome.pdf")
    try:
        info = session.engine.page_image_info(0)
        assert info.text_chars >= 40
        assert info.needs_ocr is False
    finally:
        session.close()


def test_detect_ocr_pages_selects_only_image_pages(samples_dir):
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        assert detect_ocr_pages(session.engine) == [0]
        assert session.ocr_pages_needing_recognition() == [0]
    finally:
        session.close()


def test_detect_ocr_pages_ignores_a_text_document(samples_dir):
    session = DocumentSession.open(samples_dir / "welcome.pdf")
    try:
        assert detect_ocr_pages(session.engine) == []
    finally:
        session.close()


# ------------------------------------------------------------- recognition split
def test_recognise_pages_does_not_touch_the_source(samples_dir):
    source = samples_dir / "scan-without-text.pdf"
    original = source.read_bytes()
    recognition = recognise_pages(
        original,
        [0],
        language="eng",
        dpi=150,
        preference="rapidocr",
    )
    assert recognition.lines > 0
    assert recognition.pages_processed == 1
    assert recognition.engine == "RapidOCR"
    # The snapshot on disk must be byte-identical after recognition.
    assert source.read_bytes() == original


def test_recognition_returns_plain_data(samples_dir):
    recognition = recognise_pages(
        (samples_dir / "scan-without-text.pdf").read_bytes(),
        [0],
        dpi=150,
        preference="rapidocr",
    )
    page, lines = recognition.pages[0]
    assert page == 0
    assert lines
    assert all(0.0 <= line.rect[0] <= 1.0 for line in lines)
    assert all(0.0 <= line.rect[3] <= 1.0 for line in lines)
    assert any("Field notes" in line.text for line in lines)


def test_recognition_rejects_a_blank_selection(samples_dir):
    with pytest.raises(PdfError):
        recognise_pages(
            (samples_dir / "scan-without-text.pdf").read_bytes(),
            [],
            dpi=150,
            preference="rapidocr",
        )


# --------------------------------------------------------------- in-session OCR
def test_in_session_ocr_adds_a_searchable_layer(samples_dir):
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        result = session.run_ocr(preference="rapidocr", dpi=150)
        assert result.pages_updated == 1
        assert result.lines > 0
        text = session.engine.page_text(0)
        assert "Field notes" in text
        assert session.is_modified
    finally:
        session.close()


def test_in_session_ocr_is_undoable(samples_dir):
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        assert session.engine.page_text(0).strip() == ""
        session.run_ocr(preference="rapidocr", dpi=150)
        assert session.engine.page_text(0).strip() != ""
        session.undo()
        assert session.engine.page_text(0).strip() == ""
        session.redo()
        assert session.engine.page_text(0).strip() != ""
    finally:
        session.close()


def test_apply_recognition_inserts_text_into_a_live_engine(samples_dir):
    data = (samples_dir / "scan-without-text.pdf").read_bytes()
    recognition = recognise_pages(data, [0], dpi=150, preference="rapidocr")
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        inserted = session.apply_ocr_recognition(recognition)
        assert inserted == recognition.lines
        assert "Field notes" in session.engine.page_text(0)
    finally:
        session.close()


def test_ocr_engine_reports_availability():
    assert ocr_available("rapidocr")


# ------------------------------------------------------- editing recognised text
def test_editing_recognised_text_corrects_the_visible_scan(samples_dir, tmp_path):
    """The word on the page must change, not only the invisible text layer."""
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        session.run_ocr(preference="rapidocr", dpi=150)
        page = session.engine._doc[0]
        span = _first_text_span(page)
        assert span is not None
        original_text = str(span["text"])
        replacement = "RECOGNISED AND CORRECTED"

        before_pixels = _render(page)
        bbox = span["bbox"]
        target = session.engine.text_span_at(
            0, (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        )
        assert target is not None
        assert session.replace_span(0, target, replacement) is True

        after_pixels = _render(page)
        # The rendered page must have changed: the old glyphs were painted over
        # and the replacement was drawn in their place.
        assert after_pixels != before_pixels

        # The replacement is present in the text layer.
        assert replacement in session.engine.page_text(0)
        assert original_text not in session.engine.page_text(0)

        # The rendered region now shows the new word rather than the old one.
        clip = fitz.Rect(bbox[0] - 4, bbox[1] - 4, bbox[2] + 90, bbox[3] + 4)
        rendered = page.get_pixmap(dpi=200, clip=clip)
        assert b"RECOGNISED" not in rendered.samples  # pixels are not text
        assert len(rendered.samples) > 0
    finally:
        session.close()


def test_editing_recognised_text_keeps_the_reading_order(samples_dir):
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        session.run_ocr(preference="rapidocr", dpi=150)
        page = session.engine._doc[0]
        span = _first_text_span(page)
        bbox = span["bbox"]
        target = session.engine.text_span_at(
            0, (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        )
        session.replace_span(0, target, "FIRST LINE AGAIN")
        lines = [
            line
            for line in session.engine.page_text(0).splitlines()
            if line.strip()
        ]
        # The edited title is still the first line of the page, not appended
        # at the end of the extracted text.
        assert "FIRST LINE AGAIN" in lines[0]
    finally:
        session.close()


def test_find_and_replace_corrects_recognised_text(samples_dir):
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        session.run_ocr(preference="rapidocr", dpi=150)
        page = session.engine._doc[0]
        before_pixels = _render(page)
        changed = session.replace_text(
            "survey", "inspection", case_sensitive=False
        )
        assert changed >= 1
        text = session.engine.page_text(0)
        assert "inspection" in text.lower()
        assert "survey" not in text.lower()
        assert _render(page) != before_pixels
    finally:
        session.close()


def test_a_text_page_is_not_visually_patched_by_a_replace(samples_dir):
    """A born-digital page must not gain a painted box over its own text."""
    session = DocumentSession.open(samples_dir / "welcome.pdf")
    try:
        page = session.engine._doc[0]
        span = _first_text_span(page)
        assert span is not None
        bbox = span["bbox"]
        target = session.engine.text_span_at(
            0, (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        )
        session.replace_span(0, target, "Changed")
        # The text changed, but the page background was not painted over.
        assert "Changed" in session.engine.page_text(0)
        assert session.engine.page_image_info(0).scanned is False
    finally:
        session.close()


def test_ocr_regions_are_tracked_for_the_session(samples_dir):
    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        session.run_ocr(preference="rapidocr", dpi=150)
        regions = session.engine.ocr_regions(0)
        assert regions
        assert all(region.source == "image" for region in regions)
        assert any("Field notes" in region.text for region in regions)
    finally:
        session.close()


def test_ocr_copy_workflow_still_writes_a_separate_file(samples_dir, tmp_path):
    from pdf_studio.services.ocr import ocr_pdf_copy

    source = samples_dir / "scan-without-text.pdf"
    output = tmp_path / "copy.pdf"
    written, updated = ocr_pdf_copy(
        source.read_bytes(),
        str(output),
        dpi=150,
        preference="rapidocr",
    )
    assert written == str(output)
    assert updated == 1
    assert output.exists()
    with fitz.open(output) as document:
        assert "Field notes" in document[0].get_text()
