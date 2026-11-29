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

"""Offscreen UI contract tests: chrome widgets, dialogs, and the main shell."""

from __future__ import annotations

import shutil

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, Qt, QUrl
from PySide6.QtGui import QDropEvent, QGuiApplication
from PySide6.QtWidgets import QLabel, QTabBar

from pdf_studio.core.types import Metadata, PdfSecurityInfo
from pdf_studio.services.compare import ComparisonResult, PageComparison
from pdf_studio.storage.recent import RecentFile, RecentStore
from pdf_studio.storage.settings import Settings
from pdf_studio.ui.chrome import ContextToolbar, HeaderBar, PageNumberEdit, StatusBar
from pdf_studio.ui.compare import CompareDialog
from pdf_studio.ui.home import HomeView
from pdf_studio.ui.widgets import ToolTile
from pdf_studio.ui.dialogs import (
    AboutDialog,
    CompressDialog,
    EditTextDialog,
    ExportDialog,
    FindReplaceTextDialog,
    HeaderFooterDialog,
    ImagesToPdfDialog,
    ImportPdfDialog,
    MergeDialog,
    MetadataDialog,
    NoteDialog,
    OcrDialog,
    PasswordDialog,
    PdfToImagesDialog,
    ProtectDialog,
    RedactDialog,
    SettingsDialog,
    ShortcutsDialog,
    SignatureDialog,
    SplitDialog,
    TextBoxDialog,
    UnlockDialog,
    WatermarkDialog,
)
from pdf_studio.ui.main_window import MainWindow


# --------------------------------------------------------------- chrome widgets
def test_page_number_edit_commits_and_clamps(qtbot):
    editor = PageNumberEdit()
    qtbot.addWidget(editor)
    emitted: list[int] = []
    editor.valueChanged.connect(emitted.append)
    editor.setRange(1, 12)
    editor.show()

    editor.setValue(99)
    assert editor.value() == 12
    assert editor.text() == "12"
    assert emitted == []

    editor.setValue(-4)
    assert editor.value() == 1

    editor.setText("7")
    editor.editingFinished.emit()
    assert editor.value() == 7
    assert emitted == [7]

    editor.setText("not-a-number")
    editor.editingFinished.emit()
    assert editor.value() == 7
    assert editor.text() == "7"
    assert emitted == [7]

    assert editor.width() >= 30


def test_context_toolbar_hides_removed_controls_before_deferred_delete(qtbot):
    bar = ContextToolbar()
    qtbot.addWidget(bar)
    bar.resize(600, 47)
    bar.show()
    button = bar.add_button("demo", "type", "Demo", "Demo tool", lambda: None)
    bar.finish()
    qtbot.wait(10)
    assert button.isVisible()

    bar.clear()
    assert button.isHidden()
    assert not bar._hint_title.isHidden()

    bar.deleteLater()


def test_status_bar_page_field_is_visible_and_emits_page_requests(qtbot):
    bar = StatusBar()
    qtbot.addWidget(bar)
    bar.show()
    requests: list[int] = []
    bar.pageRequested.connect(requests.append)

    bar.set_document(12, 4)
    assert bar.page_spin.value() == 5
    assert bar.page_total.text() == "of 12"
    assert bar.page_spin.isVisible()
    assert bar.page_spin.width() >= 30

    bar.page_spin.setText("9")
    bar.page_spin.editingFinished.emit()
    assert requests == [8]

    bar.set_current_page(3, 12)
    assert bar.page_spin.value() == 4
    assert requests == [8]


def test_status_bar_shows_a_visible_bottom_left_watermark(qtbot):
    bar = StatusBar()
    qtbot.addWidget(bar)
    bar.resize(1440, 34)
    bar.show()
    qtbot.wait(5)

    assert bar.credit.text() == "CodedBy:SandeepLohani"
    assert bar.credit.isVisible()
    assert bar.credit.x() < bar.first_btn.x()
    assert bar.first_btn.x() < bar.page_spin.mapTo(bar, QPoint(0, 0)).x()


def test_header_has_one_brand_label_without_duplicate_studio_text(qtbot):
    bar = HeaderBar()
    qtbot.addWidget(bar)
    bar.show()
    qtbot.wait(5)

    labels = [label.text() for label in bar.findChildren(QLabel)]
    assert labels.count("PDF Studio") == 1
    assert "STUDIO" not in labels


def test_home_quick_tools_form_an_aligned_sixteen_item_grid(qtbot):
    home = HomeView()
    qtbot.addWidget(home)
    home.resize(1200, 900)
    home.show()
    qtbot.wait(20)

    tiles = home.findChildren(ToolTile)
    assert len(tiles) == 16
    # Compact cards still keep the icon/title row plus a full description.
    assert all(tile.height() >= 84 for tile in tiles)
    assert all(
        tile._desc.height() >= tile._desc.heightForWidth(tile._desc.width())
        for tile in tiles
    )
    assert len({tile.y() for tile in tiles}) == 4
    # No hover popup on the home grid: the description is already on the card.
    assert all(not tile.toolTip() for tile in tiles)
    labels = " ".join(label.text() for label in home.findChildren(QLabel))
    assert "Fill & Sign" in labels
    assert "Split PDF" in labels
    assert "Import to PDF" in labels
    assert "Unlock PDF" in labels
    assert "Watermark" in labels
    assert "Page Numbers" in labels
    assert "LOCAL-FIRST" not in labels.upper()
    assert "Preferences" not in labels


def test_home_layout_adapts_to_every_screen_size(qtbot):
    """The home page must stay usable from small laptops to large desktops."""
    files = [
        RecentFile(
            path=f"/tmp/report-{index}.pdf",
            name=f"Quarterly-report-{index}.pdf",
            opened_at=float(1_700_000_000 - index),
            page_count=8 + index,
        )
        for index in range(8)
    ]
    home = HomeView()
    qtbot.addWidget(home)
    home.set_recent(files)
    home.show()

    for width, height in (
        (1920, 1080),
        (1440, 900),
        (1366, 768),
        (1280, 720),
        (1024, 600),
        (800, 600),
        (640, 420),
    ):
        home.resize(width, height)
        qtbot.wait(5)
        home._refresh_layout()
        qtbot.wait(5)

        tiles = home.findChildren(ToolTile)
        assert len(tiles) == 16
        assert all(tile.isVisible() and tile.width() > 0 and tile.height() > 0 for tile in tiles)
        assert all(
            tile._desc.height() >= tile._desc.heightForWidth(tile._desc.width())
            for tile in tiles
        )
        # Recents render as a single column at every size.
        assert home._recent_layout.count() == len(files)
        rows = [
            home._recent_layout.itemAt(i).widget()
            for i in range(home._recent_layout.count())
        ]
        assert all(row is not None for row in rows)
        # Hovering a recent document is intentionally calm: no popup, no repaint.
        assert all(not row.toolTip() for row in rows)
        assert all(not row.testAttribute(Qt.WA_Hover) for row in rows)
        assert home._columns in (2, 3, 4)


def test_home_tool_grid_keeps_its_rows_while_the_window_resizes(qtbot):
    """Resizing must never collapse the 16-tool grid onto overlapping rows.

    The grid is restructured whenever the column count changes, which happens
    from inside the scroll area's own resize event.  That used to leave the
    layouts above it solved against the grid's previous height, so every tile
    was stacked on a single row and the quick tools were unusable until the
    window was closed and reopened.
    """
    home = HomeView()
    qtbot.addWidget(home)
    home.show()

    # Both directions, and the widths where the column count flips between
    # 4, 3 and 2 columns.
    for width, height in (
        (1920, 1080),
        (1440, 900),
        (1280, 800),
        (1024, 700),
        (940, 760),
        (900, 700),
        (880, 680),
        (700, 560),
        (1500, 820),
        (1920, 1080),
        (1024, 700),
        (1366, 768),
        (560, 480),
    ):
        home.resize(width, height)
        qtbot.wait(5)
        home._refresh_layout()
        qtbot.wait(5)

        tiles = home.findChildren(ToolTile)
        assert len(tiles) == 16
        rows: dict[int, int] = {}
        for tile in tiles:
            rows[tile.y()] = rows.get(tile.y(), 0) + 1
        ys = sorted(rows)
        expected_rows = -(-len(tiles) // home._columns)
        # One distinct y per row, and each row holds a full column set.
        assert len(ys) == expected_rows, (width, height, ys)
        assert all(
            count == home._columns for y, count in rows.items()
        ) or rows[ys[-1]] == len(tiles) % home._columns
        # Rows sit exactly one tile plus the vertical spacing apart, which is
        # what a healthy grid looks like: no squeeze, no overlap.
        tile_height = tiles[0].height()
        spacing = home._grid_layout.verticalSpacing()
        for index in range(len(ys) - 1):
            assert ys[index + 1] - ys[index] >= tile_height, (width, height, ys)
        needed = expected_rows * tile_height + (expected_rows - 1) * spacing
        assert home._grid.height() >= needed - 1, (width, height, home._grid.height())


# --------------------------------------------------------------------- dialogs
def _comparison_result() -> ComparisonResult:
    return ComparisonResult(
        left_pages=1,
        right_pages=1,
        pages=(
            PageComparison(
                page=0,
                status="same",
                detail="No visible changes",
                left_segments=(("same", "A sample page"),),
                right_segments=(("same", "A sample page"),),
            ),
        ),
    )


def test_every_workflow_dialog_constructs_and_shows(qtbot, samples_dir, tmp_path):
    settings = Settings()
    comparison = _comparison_result()
    factories = {
        "password": lambda: PasswordDialog("project.pdf"),
        "metadata": lambda: MetadataDialog(Metadata(title="A document", author="Sandeep")),
        "merge": lambda: MergeDialog(initial=[str(samples_dir / "welcome.pdf")]),
        "images": lambda: ImagesToPdfDialog(),
        "import": lambda: ImportPdfDialog(
            initial=[str(samples_dir / "welcome.pdf")]
        ),
        "unlock": lambda: UnlockDialog(
            str(samples_dir / "welcome.pdf"),
            PdfSecurityInfo(
                encrypted=True,
                password_required=True,
                encryption="Standard V5 R6 256-bit AES",
                permissions=4,
            ),
        ),
        "pdf-to-images": lambda: PdfToImagesDialog("welcome.pdf", "welcome"),
        "split": lambda: SplitDialog(6, "welcome"),
        "protect": lambda: ProtectDialog(False),
        "protect-encrypted": lambda: ProtectDialog(True),
        "compress": lambda: CompressDialog("welcome.pdf"),
        "signature": lambda: SignatureDialog(),
        "note": lambda: NoteDialog(),
        "textbox": lambda: TextBoxDialog(),
        "watermark": lambda: WatermarkDialog(),
        "page-numbers": lambda: HeaderFooterDialog(),
        "redact": lambda: RedactDialog(3),
        "settings": lambda: SettingsDialog(settings),
        "about": lambda: AboutDialog(),
        "shortcuts": lambda: ShortcutsDialog(),
        "compare": lambda: CompareDialog("before.pdf", "after.pdf", comparison),
        "export": lambda: ExportDialog("welcome", str(tmp_path), 5),
        "replace-text": lambda: FindReplaceTextDialog(5, 0),
        "edit-text": lambda: EditTextDialog("Original line"),
        "ocr": lambda: OcrDialog(settings),
    }

    for name, factory in factories.items():
        dialog = factory()
        qtbot.addWidget(dialog)
        try:
            dialog.show()
            qtbot.wait(5)
            assert dialog.isVisible(), name
            assert dialog.windowTitle(), name
            assert dialog.width() >= 400, name
        finally:
            dialog.close()
            dialog.deleteLater()


def test_export_dialog_tracks_format_suffix_and_options(qtbot, tmp_path):
    dialog = ExportDialog("welcome", str(tmp_path), 5)
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.selected_format() == "docx"
    assert dialog.output_path().endswith("welcome.docx")
    assert "Editable paragraphs" in dialog.note.text()

    dialog.format.setCurrentIndex(1)
    assert dialog.selected_format() == "xlsx"
    assert dialog.output_path().endswith("welcome.xlsx")
    assert "worksheets" in dialog.note.text()

    dialog.format.setCurrentIndex(2)
    assert dialog.selected_format() == "pptx"
    assert dialog.output_path().endswith("welcome.pptx")
    assert "full-slide image" in dialog.note.text()

    dialog.format.setCurrentIndex(3)
    assert dialog.selected_format() == "html"
    assert dialog.output_path().endswith("welcome.html")
    assert "editable text" in dialog.note.text()


def test_find_replace_dialog_requires_search_text(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    dialog = FindReplaceTextDialog(5, 2)
    qtbot.addWidget(dialog)
    dialog.show()
    warnings: list[tuple] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        staticmethod(lambda *args, **kwargs: warnings.append(args)),
    )

    dialog._accept()
    assert warnings
    assert dialog.result() == 0

    dialog.find.setText("Read")
    dialog.replace.setText("Review")
    dialog.case.setChecked(False)
    dialog.scope.setCurrentIndex(1)
    dialog._accept()
    assert dialog.result() == dialog.DialogCode.Accepted
    values = dialog.values()
    assert values["search"] == "Read"
    assert values["replacement"] == "Review"
    assert values["case_sensitive"] is False
    assert values["scope"] == "current"


def test_edit_text_dialog_prefills_and_returns_replacement(qtbot):
    dialog = EditTextDialog("Original line")
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.text() == "Original line"
    assert dialog.field.selectedText() == "Original line"

    dialog.field.setText("Rewritten line")
    dialog._accept()
    assert dialog.result() == dialog.DialogCode.Accepted
    assert dialog.text() == "Rewritten line"


def test_ocr_dialog_exposes_local_engine_and_force_option(qtbot):
    settings = Settings()
    dialog = OcrDialog(settings)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(5)

    values = dialog.values()
    assert values["engine"] in {"auto", "rapidocr", "tesseract"}
    assert values["dpi"] in {150, 200, 300, 400, 600}
    assert values["force"] is False
    assert dialog.engine_status.text()

    dialog.force.setChecked(True)
    assert dialog.values()["force"] is True


def test_split_dialog_parses_ranges_and_reports_out_of_range(qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    dialog = SplitDialog(6, "welcome")
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.result_ranges() == [(index, index) for index in range(6)]

    dialog.every_n.setChecked(True)
    dialog.n_spin.setValue(2)
    assert dialog.result_ranges() == [(0, 1), (2, 3), (4, 5)]

    dialog.custom.setChecked(True)
    dialog.ranges.setText("1-2, 4, 6")
    assert dialog.result_ranges() == [(0, 1), (3, 3), (5, 5)]

    # Invalid ranges are rejected by the parser. Capture the warning instead of
    # opening a modal message box in the test.
    warnings: list[tuple] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        staticmethod(lambda *args, **kwargs: warnings.append(args)),
    )
    dialog.ranges.setText("9-10")
    assert dialog._parse_ranges() is None
    assert warnings


def test_protect_dialog_only_offers_removal_for_encrypted_documents(qtbot):
    plain = ProtectDialog(False)
    qtbot.addWidget(plain)
    plain.show()
    qtbot.wait(5)
    assert not plain.remove_encryption.isVisible()
    assert not plain.remove_encryption.isChecked()

    encrypted = ProtectDialog(True)
    qtbot.addWidget(encrypted)
    encrypted.show()
    qtbot.wait(5)
    assert encrypted.remove_encryption.isVisible()
    assert encrypted.permissions() == 4095

    encrypted.allow_print.setChecked(False)
    encrypted.allow_modify.setChecked(False)
    encrypted.allow_copy.setChecked(False)
    encrypted.allow_annotate.setChecked(False)
    encrypted.allow_access.setChecked(False)
    permissions = encrypted.permissions()
    for bit in (4, 8, 16, 32, 256, 512, 2048):
        assert permissions & bit == 0


def test_protect_dialog_offers_encryption_and_separate_passwords(qtbot):
    dialog = ProtectDialog(False)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(5)

    assert dialog.encryption_method() in {"aes256", "aes128", "rc4-128"}
    assert dialog.requires_open_password()
    assert dialog.user_password() is None
    assert dialog.owner_password() is None

    dialog.password.setText("open sesame")
    dialog.confirm.setText("open sesame")
    assert dialog.user_password() == "open sesame"
    assert dialog.owner_password() == "open sesame"

    dialog.separate_owner.setChecked(True)
    dialog.owner.setText("owner secret")
    dialog.owner_confirm.setText("owner secret")
    assert dialog.owner_password() == "owner secret"

    dialog.require_open.setChecked(False)
    dialog.owner.setText("permissions owner")
    assert dialog.user_password() is None
    assert dialog.owner_password() == "permissions owner"

    dialog.encryption.setCurrentIndex(dialog.encryption.findData("aes128"))
    assert dialog.encryption_method() == "aes128"


def test_import_dialog_switches_between_file_and_folder_output(qtbot, tmp_path):
    first = tmp_path / "report.docx"
    second = tmp_path / "budget.xlsx"
    first.write_bytes(b"placeholder")
    second.write_bytes(b"placeholder")
    dialog = ImportPdfDialog(initial=[str(first)])
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.sources() == [str(first)]
    assert dialog.values()["file_mode"] is True
    assert dialog.output.text().endswith("report.pdf")

    dialog.list.addItem(str(second))
    assert dialog.values()["file_mode"] is False
    assert dialog.output.text() == str(tmp_path)

    dialog.combine.setChecked(True)
    assert dialog.values()["file_mode"] is True
    assert dialog.output.text().endswith(".pdf")

    dialog.combine.setChecked(False)
    assert dialog.values()["file_mode"] is False
    assert dialog.output.text() == str(tmp_path)


def test_unlock_dialog_requires_password_and_avoids_source(qtbot, samples_dir):
    source = samples_dir / "welcome.pdf"
    security = PdfSecurityInfo(
        encrypted=True,
        password_required=True,
        encryption="Standard V5 R6 256-bit AES",
        permissions=4,
    )
    dialog = UnlockDialog(str(source), security)
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.output.text() != str(source)
    assert dialog.output.text().endswith("welcome_unlocked.pdf")
    assert dialog.password_value() is None

    dialog.password.setText("secret")
    assert dialog.password_value() == "secret"
    dialog.clean_metadata.setChecked(True)
    values = dialog.values()
    assert values["password"] == "secret"
    assert values["clean_metadata"] is True


def test_redaction_dialog_requires_explicit_confirmation(qtbot):
    from PySide6.QtWidgets import QLabel

    dialog = RedactDialog(2)
    qtbot.addWidget(dialog)
    dialog.show()
    labels = [label.text() for label in dialog.findChildren(QLabel)]
    assert any("2 selected areas" in text for text in labels)
    assert not dialog._confirm.isChecked()
    dialog._confirm.setChecked(True)
    assert dialog._confirm.isChecked()


# ---------------------------------------------------------------- main window
def test_main_window_starts_opens_switches_modes_and_returns_home(qtbot, sample_copy, tmp_path):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.resize(1440, 900)
    window.show()
    qtbot.wait(30)

    try:
        assert window.windowTitle()
        assert window.tabs.count() == 1
        assert window.center_stack.currentWidget() is window.home
        assert window._mode == "home"
        assert window.left_panel.isHidden()
        assert window.right_panel.isHidden()

        path = sample_copy("welcome.pdf")
        workspace = window.open_path(str(path))
        assert workspace is not None
        assert len(window._workspaces) == 1
        assert window.tabs.count() == 2
        assert window._mode == "read"
        assert window.center_stack.currentWidget() is workspace
        assert workspace.session.page_count == 5
        assert window.left_panel.isVisible()
        assert window.right_panel.isVisible()

        for mode in ("comment", "edit", "organize", "convert", "fill", "protect", "read"):
            window._set_mode(mode)
            qtbot.wait(5)
            assert window._mode == mode
            assert window.center_stack.currentWidget() is workspace
        assert workspace.stack.currentWidget() is workspace.viewer

        window._set_mode("organize")
        qtbot.wait(5)
        assert workspace.stack.currentWidget() is workspace.organize
        assert workspace.organize.grid.count() == 5

        # Opening the same file again should focus the existing tab, not
        # silently create a duplicate session.
        again = window.open_path(str(path))
        assert again is workspace
        assert len(window._workspaces) == 1

        window._close_workspace(workspace)
        qtbot.wait(5)
        assert len(window._workspaces) == 0
        assert window.tabs.count() == 1
        assert window._mode == "home"
        assert window.center_stack.currentWidget() is window.home
        assert window.home._recent
        window.hide()
    finally:
        for workspace in list(window._workspaces):
            workspace.stop()
            workspace.session.close()
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_main_window_accepts_uppercase_pdf_drop_and_routes_documents_to_import(
    qtbot, sample_copy, tmp_path, monkeypatch
):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        upper = tmp_path / "🔐 UPPER.PDF"
        shutil.copyfile(sample_copy("welcome.pdf"), upper)

        pdf_mime = QMimeData()
        pdf_mime.setUrls([QUrl.fromLocalFile(str(upper))])
        pdf_drop = QDropEvent(
            QPointF(30, 30),
            Qt.CopyAction,
            pdf_mime,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        window.dropEvent(pdf_drop)
        qtbot.wait(20)
        assert len(window._workspaces) == 1
        assert window._workspaces[0].session.path == upper

        imported: list[list[str]] = []
        monkeypatch.setattr(
            window,
            "import_to_pdf_workflow",
            lambda paths: imported.append(list(paths)),
        )
        toasts: list[str] = []
        monkeypatch.setattr(window, "show_toast", toasts.append)
        text_file = tmp_path / "notes.txt"
        text_file.write_text("not a PDF", encoding="utf-8")
        text_mime = QMimeData()
        text_mime.setUrls([QUrl.fromLocalFile(str(text_file))])
        text_drop = QDropEvent(
            QPointF(30, 30),
            Qt.CopyAction,
            text_mime,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        window.dropEvent(text_drop)
        assert imported == [[str(text_file)]]
        assert not toasts

        unsupported = tmp_path / "payload.exe"
        unsupported.write_bytes(b"not a document")
        other_mime = QMimeData()
        other_mime.setUrls([QUrl.fromLocalFile(str(unsupported))])
        other_drop = QDropEvent(
            QPointF(30, 30),
            Qt.CopyAction,
            other_mime,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        window.dropEvent(other_drop)
        assert toasts == [
            "Drop a PDF, Word, Excel, PowerPoint, text, HTML or image file."
        ]
    finally:
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_edit_text_tool_reaches_a_page_click(qtbot, sample_copy, tmp_path, monkeypatch):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        workspace = window.open_path(str(sample_copy("welcome.pdf")))
        assert workspace is not None
        window._set_mode("edit")
        window._set_tool("text")
        qtbot.wait(10)

        clicks: list[tuple] = []
        monkeypatch.setattr(
            window,
            "_insert_text_at",
            lambda ws, page, x, y: clicks.append((ws, page, x, y)),
        )
        page = workspace.viewer.strip.pages[0]
        qtbot.mouseClick(page, Qt.LeftButton, pos=QPoint(120, 120))
        qtbot.wait(5)
        assert clicks and clicks[0][0] is workspace
        assert clicks[0][1] == 0
    finally:
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_main_window_edit_text_rewrites_clicked_span(
    qtbot, sample_copy, tmp_path, monkeypatch
):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        workspace = window.open_path(str(sample_copy("welcome.pdf")))
        assert workspace is not None
        window._set_mode("edit")
        assert workspace.viewer.tool == "edittext"

        def edit_exec(dialog: EditTextDialog) -> int:
            dialog.field.setText("Review, read")
            dialog.accept()
            return dialog.result()

        monkeypatch.setattr(EditTextDialog, "exec", edit_exec)
        window._edit_text_at(workspace, 0, 100, 279)
        qtbot.wait(20)
        assert "Review, read" in workspace.session.page_text(0)
        assert "Read, review" not in workspace.session.page_text(0)
        assert workspace.session.undo_label == "Edit text"
        assert workspace.session.is_modified
    finally:
        monkeypatch.setattr(window, "_confirm_close", lambda _workspace: True)
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_each_document_tab_has_a_visible_close_button(
    qtbot, sample_copy, tmp_path, monkeypatch
):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        workspace = window.open_path(str(sample_copy("welcome.pdf")))
        assert workspace is not None
        index = window._tab_index(workspace)
        close = window.tabs.tabButton(index, QTabBar.RightSide)
        assert close is not None
        assert not close.icon().isNull()
        assert close.toolTip().startswith("Close welcome.pdf")

        monkeypatch.setattr(window, "_confirm_close", lambda _workspace: True)
        close.click()
        qtbot.wait(10)
        assert workspace not in window._workspaces
    finally:
        monkeypatch.setattr(window, "_confirm_close", lambda _workspace: True)
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_viewer_keyboard_copy_and_select_all_use_qt_standard_keys(
    qtbot, sample_copy, tmp_path, monkeypatch
):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        workspace = window.open_path(str(sample_copy("welcome.pdf")))
        assert workspace is not None
        copied: list[bool] = []
        selected: list[bool] = []
        monkeypatch.setattr(workspace.viewer, "copy_selection", lambda: copied.append(True))
        monkeypatch.setattr(
            workspace.viewer, "select_all_on_page", lambda: selected.append(True)
        )

        qtbot.keyClick(workspace.viewer, Qt.Key_C, Qt.ControlModifier)
        qtbot.keyClick(workspace.viewer, Qt.Key_A, Qt.ControlModifier)
        assert copied == [True]
        assert selected == [True]
    finally:
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_main_window_exposes_working_window_controls(qtbot, tmp_path):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        assert window.minimumWidth() <= 900
        assert window.minimumHeight() <= 600
        assert window.act_minimize is not None
        assert window.act_maximize is not None
        assert window.header.minimize_btn.isVisible()
        assert window.header.maximize_btn.isVisible()
        assert window.header.close_btn.isVisible()

        window.resize(900, 600)
        qtbot.wait(5)
        assert window.width() >= 860
        assert window.height() >= 560

        # The window is maximisable: the native title bar keeps its
        # maximise button and the in-app button toggles the same state.
        assert window.windowFlags() & Qt.WindowMaximizeButtonHint

        window.showMaximized()
        qtbot.wait(20)
        assert window.isMaximized()

        window.header.maximize_btn.click()
        qtbot.wait(10)
        assert not window.isMaximized()

        window.header.maximize_btn.click()
        qtbot.wait(10)
        assert window.isMaximized()

        window.toggle_maximized()
        qtbot.wait(10)
        assert not window.isMaximized()

        window.header.minimize_btn.click()
        qtbot.wait(5)
        assert window.isMinimized()
        window.showNormal()
    finally:
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_main_window_fits_the_available_screen(qtbot, tmp_path, monkeypatch):
    """A window larger than the display is shrunk and kept fully on-screen."""
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.showNormal()
    qtbot.wait(10)

    available = QGuiApplication.primaryScreen().availableGeometry()
    assert window.minimumWidth() == min(860, max(640, available.width() - 40))
    assert window.minimumHeight() == min(560, max(420, available.height() - 80))

    class FakeScreen:
        def availableGeometry(self):
            return QRect(0, 0, 1024, 768)

    monkeypatch.setattr(window, "_screen_for_rect", lambda _rect: FakeScreen())
    window.resize(2000, 1400)
    qtbot.wait(5)
    window._fit_to_screen()
    qtbot.wait(5)

    assert window.width() <= 1024
    assert window.height() <= 768
    # The frame may extend a few pixels beyond the client area on some
    # platforms, so allow the usual window-border tolerance.
    frame = window.frameGeometry()
    assert frame.left() >= -8
    assert frame.top() >= -8
    assert frame.right() <= 1024 + 8
    assert frame.bottom() <= 768 + 8

    for workspace in list(window._workspaces):
        window._close_workspace(workspace)
    window._cancel_search(clear_ui=True)
    window.hide()
    recent.close()


def test_main_window_find_replace_edits_live_document(
    qtbot, sample_copy, tmp_path, monkeypatch
):
    from PySide6.QtWidgets import QMessageBox

    from pdf_studio.ui.dialogs import FindReplaceTextDialog

    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        workspace = window.open_path(str(sample_copy("welcome.pdf")))
        assert workspace is not None

        def replace_exec(dialog: FindReplaceTextDialog) -> int:
            dialog.find.setText("A calmer place")
            dialog.replace.setText("A quieter place")
            dialog.scope.setCurrentIndex(0)
            dialog.accept()
            return dialog.result()

        monkeypatch.setattr(FindReplaceTextDialog, "exec", replace_exec)
        monkeypatch.setattr(
            QMessageBox, "question", staticmethod(lambda *args, **kwargs: QMessageBox.Yes)
        )
        window.replace_text()
        qtbot.wait(20)
        assert "A quieter place" in workspace.session.page_text(0)
        assert workspace.session.undo_label == "Replace text"
        assert workspace.session.is_modified
    finally:
        monkeypatch.setattr(window, "_confirm_close", lambda _workspace: True)
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


def test_main_window_extract_pages_validates_output(qtbot, sample_copy, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from pdf_studio.core.document import DocumentSession

    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    errors: list[tuple[str, str]] = []
    monkeypatch.setattr(window, "_show_error", lambda title, message: errors.append((title, message)))
    monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *args, **kwargs: QMessageBox.No)
    )
    try:
        path = sample_copy("welcome.pdf")
        workspace = window.open_path(str(path))
        assert workspace is not None

        selected = tmp_path / "selected.pdf"
        window._extract_pages(workspace, [1, 3], str(selected))
        assert selected.exists()
        check = DocumentSession.open(selected)
        try:
            assert check.page_count == 2
            assert "Read closely" in check.page_text(0)
        finally:
            check.close()

        # Extraction must never overwrite the document that is currently open.
        original = path.read_bytes()
        window._extract_pages(workspace, [0], str(path))
        assert path.read_bytes() == original
        assert errors and "already open" in errors[-1][1]

        # Declining an overwrite prompt leaves the existing output untouched.
        previous = selected.read_bytes()
        window._extract_pages(workspace, [2], str(selected))
        assert selected.read_bytes() == previous
        assert workspace.session.page_count == 5
    finally:
        for workspace in list(window._workspaces):
            window._close_workspace(workspace)
        window._cancel_search(clear_ui=True)
        window.hide()
        recent.close()


