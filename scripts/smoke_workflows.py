#!/usr/bin/env python3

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

"""Offscreen end-to-end smoke for the main window's content workflows.

This intentionally drives the real handlers in :class:`MainWindow` with modal
dialogs and file pickers patched to fixed answers. It covers the paths that are
awkward to exercise through pytest-qt because they use nested modal dialogs and
a background task:

* protect a copy (real encryption, background task, output prompt)
* import Word/text files to a combined PDF
* unlock a protected copy with its known password
* watermark, metadata, attachment
* image and signature appearance placement
* redaction through the viewer's selection signal
* the OCR missing-engine error path and a real local OCR copy
* Word, Excel, PowerPoint, and HTML exports
* splitting and merging PDFs through their dialogs
* click-to-edit and in-place find-and-replace text editing
* saving and reopening the result

Run from the project root:

    QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/smoke_workflows.py

Screenshots and outputs are written to a temporary directory printed at the end.
"""

from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(tempfile.mkdtemp(prefix="pdf-studio-workflow-smoke-"))
SHOTS = Path(tempfile.mkdtemp(prefix="pdf-studio-workflow-shots-"))
os.environ["PDF_STUDIO_HOME"] = str(WORK / "home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")

import pymupdf as fitz  # noqa: E402
from PySide6.QtCore import QEventLoop  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from pdf_studio.storage.recent import RecentStore  # noqa: E402
from pdf_studio.storage.settings import Settings  # noqa: E402
from pdf_studio.theme import apply_theme  # noqa: E402
from pdf_studio.ui import main_window as mw  # noqa: E402
from pdf_studio.ui.dialogs import (  # noqa: E402
    EditTextDialog,
    ExportDialog,
    FindReplaceTextDialog,
    ImportPdfDialog,
    MergeDialog,
    MetadataDialog,
    OcrDialog,
    ProtectDialog,
    RedactDialog,
    SignatureDialog,
    SplitDialog,
    TextBoxDialog,
    UnlockDialog,
    WatermarkDialog,
)


def process(app: QApplication, seconds: float = 0.15) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents(QEventLoop.AllEvents, 50)
        time.sleep(0.005)


def wait_for_tasks(app: QApplication, window, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while window._tasks and time.monotonic() < deadline:  # noqa: SLF001
        app.processEvents(QEventLoop.AllEvents, 50)
        time.sleep(0.01)
    process(app, 0.3)
    assert not window._tasks, "background task did not finish"  # noqa: SLF001


def screenshot(window, name: str) -> None:
    process(QApplication.instance(), 0.1)
    path = SHOTS / f"{name}.png"
    assert window.grab().save(str(path))
    print(f"    screenshot: {path}")


def accept_ocr_dialog(dialog: OcrDialog) -> int:
    dialog.accept()
    return dialog.result()


def export_dialog_for(path: Path, index: int):
    def run(dialog: ExportDialog) -> int:
        dialog.format.setCurrentIndex(index)
        dialog.output.setText(str(path))
        dialog.accept()
        return dialog.result()

    return run


def split_dialog_for(folder: Path):
    def run(dialog: SplitDialog) -> int:
        dialog.custom.setChecked(True)
        dialog.ranges.setText("1-2, 3")
        dialog.output_dir.setText(str(folder))
        dialog.accept()
        return dialog.result()

    return run


def merge_dialog_for(paths: list[Path], output: Path):
    def run(dialog: MergeDialog) -> int:
        dialog.list.clear()
        for path in paths:
            dialog.list.addItem(str(path))
        dialog.output.setText(str(output))
        dialog.accept()
        return dialog.result()

    return run


def replace_dialog(dialog: FindReplaceTextDialog) -> int:
    dialog.find.setText("A calmer place")
    dialog.replace.setText("A quieter place")
    dialog.scope.setCurrentIndex(0)
    dialog.accept()
    return dialog.result()


def edit_text_dialog(dialog: EditTextDialog) -> int:
    dialog.field.setText("for your documents.")
    dialog.accept()
    return dialog.result()


def main() -> int:
    app = QApplication.instance() or QApplication([])
    apply_theme(app, "light")

    settings = Settings()
    settings.set("files/keep_backup", True)
    recent = RecentStore(limit=8)
    window = mw.MainWindow(settings, recent)
    window.resize(1440, 900)
    window.show()
    process(app, 0.5)

    source = WORK / "welcome.pdf"
    shutil.copy2(ROOT / "samples" / "welcome.pdf", source)
    attachment = WORK / "review-notes.txt"
    attachment.write_text("Synthetic workflow-smoke attachment.\n", encoding="utf-8")
    image_path = ROOT / "samples" / "images" / "conversion-1.png"
    assert image_path.exists()

    workspace = window.open_path(str(source))
    assert workspace is not None
    session = workspace.session
    process(app, 0.5)
    screenshot(window, "01-opened")

    # ---------------------------------------------------------------- protect
    protected = WORK / "welcome-protected.pdf"

    def protect_exec(dialog: ProtectDialog) -> int:
        dialog.password.setText("smoke-pass-123")
        dialog.confirm.setText("smoke-pass-123")
        dialog.accept()
        return dialog.result()

    def save_file_name(*_args, **_kwargs):
        return str(protected), "PDF documents (*.pdf)"

    error_calls: list[tuple[str, str]] = []

    def critical(_parent, title, text, *_args, **_kwargs):
        error_calls.append((title, text))
        return QMessageBox.Ok

    with (
        patch.object(ProtectDialog, "exec", protect_exec),
        patch.object(QFileDialog, "getSaveFileName", save_file_name),
        patch.object(QMessageBox, "question", return_value=QMessageBox.No),
        patch.object(QMessageBox, "critical", critical),
    ):
        window.protect_copy()
        wait_for_tasks(app, window)

    assert protected.exists(), "protected copy was not written"
    check = fitz.open(protected)
    try:
        assert check.needs_pass, "protected copy is not encrypted"
        assert check.authenticate("smoke-pass-123") > 0
        assert check.page_count == 5
    finally:
        check.close()
    assert not any(title == "OCR engine not installed" for title, _ in error_calls)
    print("PASS  protect copy is encrypted and readable with the password")
    screenshot(window, "02-protected-copy")

    # ---------------------------------------------------------------- import
    imported = WORK / "imported-documents.pdf"
    import_docx = WORK / "smoke-import.docx"
    import_text = WORK / "smoke-import.md"
    from docx import Document as WordDocument

    word = WordDocument()
    word.add_heading("Imported briefing", level=1)
    word.add_paragraph("This Word document was imported by the smoke workflow.")
    word.save(import_docx)
    import_text.write_text(
        "# Imported notes\n\n- first item\n- second item\n", encoding="utf-8"
    )

    def import_exec(dialog: ImportPdfDialog) -> int:
        dialog.combine.setChecked(True)
        dialog.output.setText(str(imported))
        dialog.accept()
        return dialog.result()

    with (
        patch.object(ImportPdfDialog, "exec", import_exec),
        patch.object(QMessageBox, "question", return_value=QMessageBox.No),
    ):
        window.import_to_pdf_workflow([str(import_docx), str(import_text)])
        wait_for_tasks(app, window)

    assert imported.exists(), "combined import was not written"
    imported_pdf = fitz.open(imported)
    try:
        assert imported_pdf.page_count >= 2, "combined import lost a source"
        assert "This Word document was imported" in imported_pdf[0].get_text()
        assert "item" in imported_pdf[1].get_text()
    finally:
        imported_pdf.close()
    print("PASS  Word and Markdown imports were combined into one PDF")
    screenshot(window, "03-imported-pdf")

    # ---------------------------------------------------------------- unlock
    unlocked = WORK / "welcome-unlocked.pdf"

    def unlock_exec(dialog: UnlockDialog) -> int:
        dialog.password.setText("smoke-pass-123")
        dialog.output.setText(str(unlocked))
        dialog.accept()
        return dialog.result()

    def open_file_name(*_args, **_kwargs):
        return str(protected), "PDF documents (*.pdf)"

    with (
        patch.object(UnlockDialog, "exec", unlock_exec),
        patch.object(QFileDialog, "getOpenFileName", open_file_name),
        patch.object(QMessageBox, "question", return_value=QMessageBox.No),
    ):
        window.unlock_pdf()
        wait_for_tasks(app, window)

    assert unlocked.exists(), "unlocked copy was not written"
    unlocked_pdf = fitz.open(unlocked)
    try:
        assert not unlocked_pdf.needs_pass, "unlocked copy is still encrypted"
        assert unlocked_pdf.page_count == 5
    finally:
        unlocked_pdf.close()
    source_check = fitz.open(protected)
    try:
        assert source_check.needs_pass, "unlock modified the protected source"
    finally:
        source_check.close()
    print("PASS  protected copy was unlocked into a separate unencrypted PDF")
    screenshot(window, "04-unlocked-copy")

    # --------------------------------------------------------------- watermark
    def watermark_exec(dialog: WatermarkDialog) -> int:
        dialog.text.setText("SMOKE WATERMARK")
        dialog.opacity.setValue(22)
        dialog.diagonal.setChecked(True)
        dialog.accept()
        return dialog.result()

    with patch.object(WatermarkDialog, "exec", watermark_exec):
        window.add_watermark()
    process(app, 0.4)
    assert "SMOKE WATERMARK" in session.page_text(0), "watermark missing from page text"
    assert session.is_modified
    print("PASS  watermark added to the live session")

    # ---------------------------------------------------------------- metadata
    def metadata_exec(dialog: MetadataDialog) -> int:
        dialog.title_edit.setText("Smoke Test Title")
        dialog.author_edit.setText("Workflow Smoke")
        dialog.accept()
        return dialog.result()

    with patch.object(MetadataDialog, "exec", metadata_exec):
        window.edit_metadata()
    process(app, 0.3)
    assert session.metadata().title == "Smoke Test Title"
    assert session.metadata().author == "Workflow Smoke"
    print("PASS  metadata updated")

    # -------------------------------------------------------------- attachment
    def open_attachment(*_args, **_kwargs):
        return str(attachment), "All files (*)"

    with (
        patch.object(QFileDialog, "getOpenFileName", open_attachment),
        patch.object(QMessageBox, "question", return_value=QMessageBox.No),
    ):
        window.attach_file()
    process(app, 0.3)
    names = [item.name for item in session.attachments()]
    assert "review-notes.txt" in names, names
    assert session.attachment_bytes("review-notes.txt") == attachment.read_bytes()
    print("PASS  attachment embedded and readable in the live session")
    screenshot(window, "05-stamped-metadata")

    # ----------------------------------------------------------- image + sign
    before = fitz.open(stream=session.snapshot_bytes(), filetype="pdf")
    try:
        images_before = len(before[0].get_images(full=True))
    finally:
        before.close()

    def open_image(*_args, **_kwargs):
        return str(image_path), "Images (*.png *.jpg)"

    with patch.object(QFileDialog, "getOpenFileName", open_image):
        window._place_image_at(workspace, 0, 90, 470)  # noqa: SLF001
    process(app, 0.4)

    def signature_exec(dialog: SignatureDialog) -> int:
        dialog.name_edit.setText("Sandeep")
        dialog._accept()  # noqa: SLF001 - emulates pressing "Use signature"
        return dialog.result()

    with patch.object(SignatureDialog, "exec", signature_exec):
        window._signature_clicked(workspace, 0, 320, 640)  # noqa: SLF001
    process(app, 0.4)
    assert window._signature_png is None  # noqa: SLF001

    after = fitz.open(stream=session.snapshot_bytes(), filetype="pdf")
    try:
        images_after = len(after[0].get_images(full=True))
    finally:
        after.close()
    assert images_after >= images_before + 2, (images_before, images_after)
    assert "not a cryptographic signature" in window.toast._label.text().lower()  # noqa: SLF001
    print("PASS  image and visual signature appearance placed")

    # -------------------------------------------------------------- text box
    def textbox_exec(dialog: TextBoxDialog) -> int:
        dialog.text.setPlainText("Smoke test text box\nSecond line")
        dialog._accept()  # noqa: SLF001 - emulates pressing "Add text"
        return dialog.result()

    with patch.object(TextBoxDialog, "exec", textbox_exec):
        window._add_textbox_at(workspace, 0, 120, 120)  # noqa: SLF001
    process(app, 0.4)

    boxed = fitz.open(stream=session.snapshot_bytes(), filetype="pdf")
    try:
        free_text = [
            (annot.type[1], annot.info.get("content", ""))
            for page in boxed
            for annot in (page.annots() or [])
            if annot.type[1] == "FreeText"
        ]
    finally:
        boxed.close()
    assert free_text, (
        f"the text box annotation was not created; toast={window.toast._label.text()!r}"
    )
    assert "Second line" in free_text[0][1]
    print("PASS  text box annotation created with a second line")

    # --------------------------------------------------------------- redaction
    needle = "Annotate without leaving the page"
    matches = session.search_page(1, needle)
    assert matches, "redaction target not found"
    assert needle in session.page_text(1)

    def redact_exec(dialog: RedactDialog) -> int:
        dialog._confirm.setChecked(True)  # noqa: SLF001
        dialog.accept()
        return dialog.result()

    window._set_mode("protect")  # noqa: SLF001
    with patch.object(RedactDialog, "exec", redact_exec):
        workspace.viewer.redactionRequested.emit(1, matches[0].rects)
    process(app, 0.5)
    assert needle not in session.page_text(1), "redaction did not remove underlying text"
    assert session.undo_label == "Redact content"
    print("PASS  redaction removed underlying text through viewer signal")
    window.goto_page(1)
    process(app, 1.0)
    screenshot(window, "06-redacted")

    # -------------------------------------------------------------------- OCR
    error_calls.clear()
    with (
        patch.object(OcrDialog, "exec", accept_ocr_dialog),
        patch.object(mw, "ocr_available", return_value=False),
        patch.object(mw, "ocr_engine_label", return_value=""),
        patch.object(QMessageBox, "critical", critical),
    ):
        window.ocr_document()
    assert error_calls, "OCR missing-engine path did not report an error"
    title, text = error_calls[-1]
    assert title == "OCR engine not available"
    assert "No OCR was run" in text
    assert not list(WORK.glob("welcome_ocr*"))
    print("PASS  OCR missing-engine path reports honestly and writes nothing")

    scan_source = WORK / "scan-without-text.pdf"
    shutil.copy2(ROOT / "samples" / "scan-without-text.pdf", scan_source)
    scan_workspace = window.open_path(str(scan_source))
    assert scan_workspace is not None
    process(app, 0.4)
    scan_output = WORK / "scan-without-text_ocr.pdf"

    def save_ocr_name(*_args, **_kwargs):
        return str(scan_output), "PDF documents (*.pdf)"

    error_calls.clear()
    with (
        patch.object(OcrDialog, "exec", accept_ocr_dialog),
        patch.object(QFileDialog, "getSaveFileName", save_ocr_name),
        patch.object(QMessageBox, "question", return_value=QMessageBox.No),
        patch.object(QMessageBox, "critical", critical),
    ):
        window.ocr_document()
        wait_for_tasks(app, window, timeout=45.0)
    assert not error_calls, error_calls
    assert scan_output.exists(), "real OCR copy was not written"
    with fitz.open(scan_output) as ocr_check:
        ocr_text = ocr_check[0].get_text()
        assert "Field notes" in ocr_text
        assert "site boundary before the survey" in ocr_text
    ocr_workspace = window._active_workspace()  # noqa: SLF001
    assert ocr_workspace is not None
    assert Path(ocr_workspace.session.display_path) == scan_output.resolve()
    assert window._mode == "edit"  # noqa: SLF001
    assert ocr_workspace.viewer.tool == "edittext"
    print("PASS  OCR copy is searchable and opens ready for click-to-edit")
    window._activate_workspace(workspace, "read")  # noqa: SLF001
    process(app, 0.4)
    screenshot(window, "07-ocr-copy")

    # ---------------------------------------------------------------- exports
    exports = [
        ("docx", 0, WORK / "welcome-export.docx"),
        ("xlsx", 1, WORK / "welcome-export.xlsx"),
        ("pptx", 2, WORK / "welcome-export.pptx"),
        ("html", 3, WORK / "welcome-export.html"),
    ]
    for _label, index, output in exports:
        error_calls.clear()
        with (
            patch.object(ExportDialog, "exec", export_dialog_for(output, index)),
            patch.object(QMessageBox, "question", return_value=QMessageBox.No),
            patch.object(QMessageBox, "critical", critical),
        ):
            window.export_document()
            wait_for_tasks(app, window, timeout=45.0)
        assert not error_calls, error_calls
        assert output.exists(), f"export did not create {output}"
        assert output.stat().st_size > 1000, output
    html_export = (WORK / "welcome-export.html").read_text(encoding="utf-8")
    assert "A calmer place" in html_export
    assert 'class="pdf-page"' in html_export
    print("PASS  Word, Excel, PowerPoint, and HTML exports were written locally")

    # -------------------------------------------------------- in-place edit
    with patch.object(EditTextDialog, "exec", edit_text_dialog):
        window._edit_text_at(workspace, 0, 178, 196)  # noqa: SLF001
    process(app, 0.4)
    assert "for your documents." in session.page_text(0)
    assert "for your PDFs." not in session.page_text(0)
    assert session.undo_label == "Edit text"
    print("PASS  click-to-edit rewrote one existing text span")

    with (
        patch.object(FindReplaceTextDialog, "exec", replace_dialog),
        patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
    ):
        window.replace_text()
    process(app, 0.4)
    assert "A quieter place" in session.page_text(0)
    assert session.undo_label == "Replace text"
    print("PASS  find-and-replace edited PDF text in place")

    # ------------------------------------------------------------------- save
    screenshot(window, "08-before-save")
    assert window._save_workspace(workspace)  # noqa: SLF001
    process(app, 0.5)
    assert not session.is_modified
    assert source.exists()
    assert (WORK / "welcome.pdf.bak").exists(), "expected a backup on overwrite"

    reopened = fitz.open(source)
    try:
        assert reopened.page_count == 5
        assert reopened.metadata.get("title") == "Smoke Test Title"
        assert reopened.metadata.get("author") == "Workflow Smoke"
        assert "SMOKE WATERMARK" in reopened[0].get_text()
        assert needle not in reopened[1].get_text()
        assert "review-notes.txt" in reopened.embfile_names()
        assert len(reopened[0].get_images(full=True)) >= images_before + 2
    finally:
        reopened.close()
    print("PASS  saved document reopens with all changes, redaction, and backup")
    screenshot(window, "08-saved")

    # ------------------------------------------------------------ split/merge
    split_dir = WORK / "split"
    with (
        patch.object(SplitDialog, "exec", split_dialog_for(split_dir)),
        patch.object(QMessageBox, "critical", critical),
    ):
        window.split_document()
        wait_for_tasks(app, window, timeout=45.0)
    split_files = sorted(split_dir.glob("*.pdf"))
    assert len(split_files) == 2, [path.name for path in split_files]
    split_counts = []
    for path in split_files:
        part = fitz.open(path)
        try:
            split_counts.append(part.page_count)
        finally:
            part.close()
    assert split_counts == [2, 1], split_counts
    print("PASS  split created two PDFs with the requested page ranges")

    merged_path = WORK / "merged.pdf"
    with (
        patch.object(
            MergeDialog,
            "exec",
            merge_dialog_for(
                [source, ROOT / "samples" / "project-form.pdf"],
                merged_path,
            ),
        ),
        patch.object(QMessageBox, "critical", critical),
    ):
        window.merge_dialog()
        wait_for_tasks(app, window, timeout=45.0)
    merged = fitz.open(merged_path)
    try:
        assert merged.page_count == 7, merged.page_count
    finally:
        merged.close()
    merged_workspace = window._active_workspace()  # noqa: SLF001
    assert merged_workspace is not None
    assert Path(merged_workspace.session.display_path) == merged_path.resolve()
    window._close_workspace(merged_workspace)  # noqa: SLF001
    process(app, 0.3)
    print("PASS  merge combined seven pages and reopened the result")

    # ------------------------------------------------------------- dark theme
    window.toggle_theme()
    process(app, 0.5)
    assert settings.theme == "dark"
    screenshot(window, "09-dark-theme")
    window.toggle_theme()
    process(app, 0.3)
    assert settings.theme == "light"
    print("PASS  light/dark theme toggle repaints the shell and panels")

    # ---------------------------------------------------------------- shutdown
    assert window.close()
    process(app, 0.3)
    print(f"\nAll workflow smoke checks passed.\nOutputs: {WORK}\nScreenshots: {SHOTS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
