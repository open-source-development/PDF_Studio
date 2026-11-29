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

"""Regression tests for the fixes reported against the 0.1.0 preview.

These cover four defects:

* the FreeText annotation failed outright on PyMuPDF 2.0 because
  ``border_color`` was passed without rich text,
* the Enter key triggered the wrong button in dialogs (Cancel or Browse),
* the "New blank PDF" authoring command was still offered,
* the window title repeated the product name.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMenu, QPushButton

from pdf_studio.storage.recent import RecentStore
from pdf_studio.storage.settings import Settings
from pdf_studio.ui.dialogs import NoteDialog, SplitDialog, TextBoxDialog
from pdf_studio.ui.main_window import MainWindow


# --------------------------------------------------------------------- engine
def test_freetext_annotation_is_created_with_multiline_content(session_for):
    """A text box must be created, not raise, and keep its line breaks."""
    session = session_for("welcome.pdf")
    info = session.add_freetext(0, (60, 60, 320, 160), "First line\nSecond line")

    assert info.type_name == "FreeText"
    assert "First line" in info.content
    assert "Second line" in info.content

    annotations = session.annotations(0)
    assert any(annot.type_name == "FreeText" for annot in annotations)


def test_freetext_annotation_survives_a_save_and_reopen(session_for, tmp_path):
    session = session_for("welcome.pdf")
    session.add_freetext(0, (60, 60, 320, 160), "Saved text box")
    target = tmp_path / "textbox.pdf"
    session.save_as(target)

    from pdf_studio.core.document import DocumentSession

    reopened = DocumentSession(target)
    try:
        names = [annot.type_name for annot in reopened.annotations(0)]
        assert "FreeText" in names
    finally:
        reopened.close()


# -------------------------------------------------------------------- dialogs
def test_text_box_dialog_accepts_enter_for_a_new_line(qtbot):
    dialog = TextBoxDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(20)

    editor = dialog.text
    editor.setFocus()
    qtbot.keyClick(editor, Qt.Key_A)
    qtbot.keyClick(editor, Qt.Key_Return)
    qtbot.keyClick(editor, Qt.Key_B)

    assert editor.toPlainText() == "a\nb"
    # The dialog must stay open: Enter inside the editor is a line break,
    # not a confirmation and not a cancel.
    assert dialog.isVisible()


def test_text_box_dialog_has_no_word_processor_font_controls(qtbot):
    from PySide6.QtWidgets import QLabel, QSpinBox

    dialog = TextBoxDialog()
    qtbot.addWidget(dialog)

    assert not isinstance(dialog.size, QSpinBox)
    assert dialog.findChildren(QSpinBox) == []
    labels = [child.text().lower() for child in dialog.findChildren(QLabel)]
    assert not any("font size" in text for text in labels)
    assert not any("bold" in text or "italic" in text or "bullet" in text for text in labels)


def test_enter_confirms_a_dialog_instead_of_cancelling_it(qtbot):
    """The accept button must be the dialog default, never Cancel or Browse."""
    dialog = SplitDialog(12, "document")
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(20)

    defaults = [b.text() for b in dialog.findChildren(QPushButton) if b.isDefault()]
    assert defaults == ["Split PDF"]

    for button in dialog.findChildren(QPushButton):
        assert not button.autoDefault() or button.isDefault()


def test_note_dialog_enter_creates_a_new_line(qtbot):
    dialog = NoteDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(20)

    editor = dialog.text
    editor.setFocus()
    qtbot.keyClick(editor, Qt.Key_X)
    qtbot.keyClick(editor, Qt.Key_Return)
    qtbot.keyClick(editor, Qt.Key_Y)

    assert editor.toPlainText() == "x\ny"
    assert dialog.isVisible()


# ------------------------------------------------------------------ main shell
def test_new_blank_pdf_is_not_offered(qtbot, tmp_path):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    try:
        assert not hasattr(window, "act_new")
        assert not hasattr(window, "new_blank")

        menu = window.build_app_menu()
        try:
            labels = [action.text() for action in menu.actions()]
            for submenu in menu.actions():
                if submenu.menu() is not None:
                    labels.extend(action.text() for action in submenu.menu().actions())
            assert "New blank PDF" not in labels
        finally:
            menu.deleteLater()
    finally:
        for workspace in list(window._workspaces):
            workspace.stop()
        window.hide()
        recent.close()


def test_window_title_is_not_repeated(qtbot, tmp_path):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    try:
        assert window.windowTitle() == "PDF Studio"
        assert "workspace" not in window.windowTitle().lower()
    finally:
        window.hide()
        recent.close()


def test_home_eyebrow_uses_the_product_name(qtbot):
    from pdf_studio.ui.home import HomeView

    home = HomeView()
    qtbot.addWidget(home)
    texts = [child.text() for child in home.findChildren(type(home._hero_title))]
    assert "ALL-IN-ONE PDF STUDIO" in texts
    assert "DOCUMENT WORKSPACE" not in texts


def test_window_can_be_maximised(qtbot, tmp_path):
    """The window keeps its maximise control in the window chrome."""
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    try:
        assert window.act_maximize is not None
        assert window.header.maximize_btn.isVisible()
        assert window.windowFlags() & Qt.WindowMaximizeButtonHint

        window.showMaximized()
        qtbot.wait(40)
        assert window.isMaximized()

        window.toggle_maximized()
        qtbot.wait(20)
        assert not window.isMaximized()
    finally:
        window.hide()
        recent.close()


def test_overflow_menu_does_not_offer_maximising(qtbot, tmp_path):
    """The ``...`` menu (and its Help section) has no maximise entry."""
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    try:
        menu = window.build_app_menu()
        submenus = {
            sub.title(): [action.text() for action in sub.actions()]
            for sub in menu.findChildren(QMenu)
            if sub is not menu
        }
        labels = [action.text() for action in menu.actions()]
        for items in submenus.values():
            labels.extend(items)
        assert not any("maximi" in label.lower() for label in labels)

        assert submenus["Help"] == [
            "Keyboard shortcuts",
            "Preferences…",
            "Legal & licences…",
            "About PDF Studio",
        ]
    finally:
        window.hide()
        recent.close()


def test_header_has_no_help_button(qtbot, tmp_path):
    """The book icon and its hover hint are gone from the header."""
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    window = MainWindow(settings=settings, recent=recent)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(20)
    try:
        assert not hasattr(window.header, "help_btn")
        tooltips = [
            button.toolTip() for button in window.header.findChildren(type(window.header.menu_btn))
        ]
        assert not any("shortcuts" in tip.lower() for tip in tooltips)
    finally:
        window.hide()
        recent.close()
