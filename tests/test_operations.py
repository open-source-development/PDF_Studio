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

"""Content-changing workflows, including destructive operations."""

from __future__ import annotations

import pytest

from pdf_studio.core.document import DocumentSession
from pdf_studio.core.types import Metadata


def test_markup_and_note_lifecycle(session_for):
    session = session_for("welcome.pdf")
    match = session.search_page(0, "A calmer place")[0]

    annotation = session.add_markup(
        0,
        match.rects,
        "highlight",
        color=(1.0, 0.9, 0.2),
        author="Reviewer",
        content="Read this first",
    )
    assert annotation.author == "Reviewer"
    assert annotation.type_name.lower() == "highlight"
    assert session.annotations(0)

    note = session.add_note(0, (120, 220), "A point to discuss", author="Reviewer")
    assert note.content == "A point to discuss"
    assert len(session.annotations(0)) >= 2

    session.flatten_annotations()
    assert session.annotations(0) == []

    session.undo()
    assert session.annotations(0)


def test_redaction_removes_the_underlying_text(session_for, tmp_path):
    session = session_for("welcome.pdf")
    needle = "Annotate without leaving the page"
    match = session.search_page(1, needle)
    assert match
    assert needle in session.page_text(1)

    session.redact(1, match[0].rects)

    assert needle not in session.page_text(1)
    assert session.is_modified
    assert session.undo_label == "Redact content"

    target = tmp_path / "redacted.pdf"
    session.save_as(target)
    reopened = DocumentSession.open(target)
    try:
        assert needle not in reopened.page_text(1)
        assert reopened.page_count == 5
    finally:
        reopened.close()


def test_watermark_page_numbers_and_metadata_survive_save(session_for, tmp_path):
    session = session_for("welcome.pdf")
    session.add_watermark("CONFIDENTIAL", opacity=0.2, diagonal=True)
    session.add_page_numbers(position="bottom_right", start=7)
    session.set_metadata(
        Metadata(
            title="Board pack",
            author="Operations",
            subject="Local-first review",
            keywords="pdf, review",
        )
    )

    assert session.page_count == 5
    assert "CONFIDENTIAL" in session.page_text(0)
    assert "11" in session.page_text(4)
    assert session.metadata().title == "Board pack"

    target = tmp_path / "stamped.pdf"
    session.save_as(target)
    reopened = DocumentSession.open(target)
    try:
        assert "CONFIDENTIAL" in reopened.page_text(0)
        assert "11" in reopened.page_text(4)
        assert reopened.metadata().title == "Board pack"
    finally:
        reopened.close()


def test_attachment_add_read_undo_remove_and_sanitize(session_for, tmp_path):
    session = session_for("welcome.pdf")
    attachment = tmp_path / "notes.txt"
    attachment.write_text("Synthetic attachment payload.\n", encoding="utf-8")

    session.add_attachment(str(attachment), "review-notes.txt")
    records = session.attachments()
    assert [record.name for record in records] == ["review-notes.txt"]
    assert session.attachment_bytes("review-notes.txt") == attachment.read_bytes()
    assert session.undo_label == "Add attachment"

    session.undo()
    assert session.attachments() == []
    session.redo()
    assert session.attachment_bytes("review-notes.txt") == attachment.read_bytes()

    session.sanitize(remove_attachments=True, remove_links=True)
    assert session.attachments() == []

    session.add_attachment(str(attachment), "again.txt")
    session.remove_attachment("again.txt")
    assert session.attachments() == []


def test_image_placement_and_page_operations(session_for, samples_dir, tmp_path):
    session = session_for("welcome.pdf")
    image = samples_dir / "images" / "conversion-1.png"
    assert image.exists()

    session.place_image(0, (80, 560, 260, 680), path=str(image))
    assert session.is_modified

    session.insert_blank_page(1)
    assert session.page_count == 6
    session.duplicate_page(0)
    assert session.page_count == 7
    session.move_page(6, 0)
    assert session.page_count == 7

    target = tmp_path / "with-image.pdf"
    session.save_as(target)
    reopened = DocumentSession.open(target)
    try:
        assert reopened.page_count == 7
        assert reopened.page_size(0) == pytest.approx((595, 842))
    finally:
        reopened.close()


def test_text_insertion_and_textbox_insertion(session_for, tmp_path):
    session = session_for("welcome.pdf")
    session.insert_text(0, (70, 700), "Free text line", font_size=14)
    session.insert_textbox(0, (70, 720, 400, 800), "A paragraph placed on the page.", font_size=11)
    assert "Free text line" in session.page_text(0)
    assert "A paragraph placed on the page." in session.page_text(0)

    target = tmp_path / "text.pdf"
    session.save_as(target)
    reopened = DocumentSession.open(target)
    try:
        assert "Free text line" in reopened.page_text(0)
    finally:
        reopened.close()


def test_clean_metadata_removes_identifying_fields(session_for):
    session = session_for("welcome.pdf")
    session.set_metadata(
        Metadata(
            title="Secret title",
            author="Secret author",
            subject="Secret subject",
            keywords="secret",
            creator="Secret creator",
            producer="Secret producer",
        )
    )
    session.clean_metadata()
    metadata = session.metadata()
    for value in (
        metadata.title,
        metadata.author,
        metadata.subject,
        metadata.keywords,
        metadata.creator,
        metadata.producer,
    ):
        assert value == ""
