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

"""Document-session correctness: history, dirty state, and safe saves."""

from __future__ import annotations

import pytest

from pdf_studio.core.document import DocumentSession
from pdf_studio.core.errors import PdfOperationError, PdfPasswordRequired
from pdf_studio.core.types import Metadata


def test_session_starts_clean_and_undo_redo_restores_exact_state(session_for):
    session = session_for("welcome.pdf")
    changes: list[bool] = []
    session.modifiedChanged.connect(changes.append)

    assert session.page_count == 5
    assert not session.is_modified
    assert not session.can_undo
    assert not session.can_redo

    session.rotate_pages([0], 90)

    assert session.page_rotation(0) == 90
    assert session.is_modified
    assert session.can_undo
    assert session.undo_label == "Rotate pages"
    assert changes == [True]

    assert session.undo() == "Rotate pages"
    assert session.page_rotation(0) == 0
    assert not session.is_modified
    assert not session.can_undo
    assert session.can_redo
    assert changes == [True, False]

    assert session.redo() == "Rotate pages"
    assert session.page_rotation(0) == 90
    assert session.is_modified
    assert changes == [True, False, True]


def test_undo_stack_is_bounded(session_for):
    session = session_for("welcome.pdf")
    for _ in range(session.MAX_UNDO_ENTRIES + 3):
        session.rotate_pages([0], 90)
    assert session.can_undo
    assert len(session._undo) == session.MAX_UNDO_ENTRIES


def test_replace_text_is_undoable_and_no_match_keeps_document_clean(session_for):
    session = session_for("welcome.pdf")
    assert "Read, review" in session.page_text(0)

    count = session.replace_text(
        "Read, review", "Review, read", pages=[0]
    )
    assert count == 1
    assert "Review, read" in session.page_text(0)
    assert "Read, review" not in session.page_text(0)
    assert session.is_modified
    assert session.undo_label == "Replace text"

    assert session.undo() == "Replace text"
    assert "Read, review" in session.page_text(0)
    assert not session.is_modified

    assert session.redo() == "Replace text"
    assert "Review, read" in session.page_text(0)

    clean = session_for("welcome.pdf")
    assert clean.replace_text("text-that-is-not-present", "replacement") == 0
    assert not clean.is_modified
    assert not clean.can_undo


def test_replace_text_supports_case_insensitive_and_empty_replacement(session_for):
    session = session_for("welcome.pdf")
    count = session.replace_text(
        "read, review", "", case_sensitive=False, pages=[0]
    )
    assert count == 1
    assert "Read, review" not in session.page_text(0)
    assert session.is_modified


def test_edit_single_text_span_is_precise_and_undoable(session_for):
    session = session_for("welcome.pdf")
    span = session.text_span_at(0, 100, 279)
    assert span is not None
    assert "Read, review" in span.text

    assert session.text_span_at(0, 10, 10) is None
    assert session.replace_span(0, span, span.text) is False
    assert not session.is_modified

    assert session.replace_span(0, span, "Review, read") is True
    assert "Review, read" in session.page_text(0)
    assert "Read, review" not in session.page_text(0)
    assert session.undo_label == "Edit text"

    assert session.undo() == "Edit text"
    assert "Read, review" in session.page_text(0)
    assert not session.is_modified


def test_save_clears_dirty_state_and_tracks_saved_position(session_for, tmp_path):
    session = session_for("welcome.pdf")
    session.insert_text(0, (80, 120), "Saved annotation text")
    target = tmp_path / "saved.pdf"

    assert session.save_as(target) == target.resolve()
    assert target.exists()
    assert not session.is_modified

    # An undo away from the saved state dirties the document; redo returns to
    # the exact state that is on disk and the tab is clean again.
    session.undo()
    assert session.is_modified
    session.redo()
    assert not session.is_modified

    # Further edits and a second save must produce a backup of the first file.
    first_bytes = target.read_bytes()
    session.rotate_pages([0], 90)
    session.save_as(target)
    backup = target.with_name(target.name + ".bak")
    assert backup.exists()
    assert backup.read_bytes() == first_bytes
    assert not session.is_modified

    reopened = DocumentSession.open(target)
    try:
        assert reopened.page_count == 5
        assert reopened.page_rotation(0) == 90
        assert "Saved annotation text" in reopened.page_text(0)
        assert not reopened.is_modified
    finally:
        reopened.close()


def test_mark_saved_external_uses_current_state_token(session_for, tmp_path):
    session = session_for("welcome.pdf")
    session.rotate_pages([0], 90)
    session.mark_saved_external(tmp_path / "external.pdf")

    assert not session.is_modified
    assert session.path == (tmp_path / "external.pdf").resolve()

    session.undo()
    assert session.is_modified
    session.redo()
    assert not session.is_modified


def test_save_replaces_target_atomically_without_stray_temp_files(session_for, tmp_path):
    session = session_for("welcome.pdf")
    session.add_watermark("DRAFT", opacity=0.2)
    target = tmp_path / "atomic.pdf"
    session.save_as(target)

    assert target.exists()
    assert target.stat().st_size > 0
    assert not list(tmp_path.glob(".pdfstudio-*"))


def test_save_to_folder_is_rejected(session_for, tmp_path):
    session = session_for("welcome.pdf")
    with pytest.raises(PdfOperationError):
        session.save_as(tmp_path)
    assert session.is_modified is False


def test_form_fill_undo_and_round_trip_through_save(session_for, tmp_path):
    session = session_for("project-form.pdf")
    fields = {field.name: field for field in session.form_fields()}
    assert "full_name" in fields
    assert fields["full_name"].value in ("", None)

    session.set_form_value(0, "full_name", "Ada Lovelace")
    assert {field.name: field.value for field in session.form_fields()}["full_name"] == "Ada Lovelace"
    assert session.is_modified

    session.undo()
    assert {field.name: field.value for field in session.form_fields()}["full_name"] in ("", None)
    assert not session.is_modified

    session.redo()
    target = tmp_path / "filled.pdf"
    session.save_as(target)

    reopened = DocumentSession.open(target)
    try:
        saved = {field.name: field.value for field in reopened.form_fields()}
        assert saved["full_name"] == "Ada Lovelace"
    finally:
        reopened.close()


def test_password_protected_save_and_reopen(session_for, tmp_path):
    session = session_for("welcome.pdf")
    target = tmp_path / "protected.pdf"
    session.save_as(target, user_password="correct horse", owner_password="correct horse")

    with pytest.raises(PdfPasswordRequired):
        DocumentSession.open(target)

    with pytest.raises(PdfPasswordRequired) as wrong:
        DocumentSession.open(target, password="wrong")
    assert wrong.value.incorrect is True

    opened = DocumentSession.open(target, password="correct horse")
    try:
        assert opened.is_encrypted
        assert opened.page_count == 5
    finally:
        opened.close()


def test_saving_authenticated_pdf_preserves_owner_password_and_permissions(session_for, tmp_path):
    """A normal save must not promote the user password to owner.

    Opening a protected PDF with its user password and saving used to
    re-encrypt with that user password as the owner password and full
    permissions. The original owner credential and restrictions were lost.
    """
    import pymupdf as fitz

    session = session_for("welcome.pdf")
    protected = tmp_path / "protected.pdf"
    session.save_as(
        protected,
        user_password="reader-pass",
        owner_password="owner-pass",
        permissions=0,
    )

    original = fitz.open(str(protected))
    try:
        assert original.needs_pass
        assert original.authenticate("reader-pass") != 0
        original_user_permissions = original.permissions
    finally:
        original.close()

    original = fitz.open(str(protected))
    try:
        assert original.authenticate("owner-pass") != 0
        original_owner_permissions = original.permissions
    finally:
        original.close()
    assert original_owner_permissions != original_user_permissions

    opened = DocumentSession.open(protected, password="reader-pass")
    try:
        assert opened.is_encrypted
        opened.rotate_pages([0], 90)
        # History snapshots must retain encryption too, not just the live
        # engine. Restoring a plain snapshot would strip the protection.
        opened.undo()
        opened.redo()
        saved = tmp_path / "edited.pdf"
        opened.save_as(saved)
    finally:
        opened.close()

    user_view = fitz.open(str(saved))
    try:
        assert user_view.needs_pass
        assert user_view.authenticate("reader-pass") != 0
        assert user_view.permissions == original_user_permissions
        assert user_view[0].rotation == 90
    finally:
        user_view.close()

    owner_view = fitz.open(str(saved))
    try:
        assert owner_view.needs_pass
        assert owner_view.authenticate("owner-pass") != 0
        assert owner_view.permissions == original_owner_permissions
    finally:
        owner_view.close()


def test_encrypted_snapshot_preserves_text_and_metadata(session_for, tmp_path):
    """PyMuPDF must not corrupt PDF_ENCRYPT_KEEP output after authentication.

    Reading ``needs_pass`` after an authenticated open used to invalidate the
    key used by later encrypted snapshots. The result still opened with the
    password, but text and metadata were unreadable.
    """
    source = session_for("welcome.pdf")
    protected = tmp_path / "protected.pdf"
    source.save_as(
        protected,
        user_password="reader-pass",
        owner_password="owner-pass",
    )

    opened = DocumentSession.open(protected, password="reader-pass")
    try:
        opened.set_metadata(Metadata(title="Confidential plan"))
        snapshot = opened.encrypted_snapshot()
        plain_snapshot = opened.snapshot_bytes()
        saved = tmp_path / "edited.pdf"
        opened.save_as(saved)
    finally:
        opened.close()

    for path in (saved,):
        check = DocumentSession.open(path, password="reader-pass")
        try:
            assert check.metadata().title == "Confidential plan"
            assert "PDF STUDIO" in check.page_text(0)
        finally:
            check.close()

    recovered = DocumentSession.recover(
        snapshot,
        source_path=str(protected),
        password="reader-pass",
    )
    try:
        assert recovered.metadata().title == "Confidential plan"
        assert "PDF STUDIO" in recovered.page_text(0)
    finally:
        recovered.close()

    # The decrypted snapshot used by rendering and search must also be intact.
    plain = DocumentSession.recover(plain_snapshot)
    try:
        assert plain.metadata().title == "Confidential plan"
        assert "PDF STUDIO" in plain.page_text(0)
    finally:
        plain.close()


def test_metadata_and_cleaning_are_undoable(session_for):
    session = session_for("welcome.pdf")
    session.set_metadata(Metadata(title="Quarterly plan", author="Dev Team"))
    values = session.metadata()
    assert values.title == "Quarterly plan"
    assert values.author == "Dev Team"

    session.undo()
    assert session.metadata().title != "Quarterly plan"

    session.set_metadata(Metadata(title="Quarterly plan", author="Dev Team"))
    session.clean_metadata()
    cleaned = session.metadata()
    assert cleaned.title == ""
    assert cleaned.author == ""


def test_delete_cannot_remove_every_page(session_for):
    session = session_for("compare-after.pdf")
    with pytest.raises(PdfOperationError):
        session.delete_pages(list(range(session.page_count)))
    assert session.page_count == 3
