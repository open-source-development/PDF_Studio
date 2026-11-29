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

"""Tests for the legal layer.

The application, the repository documents and the installers must show the
same wording, so these tests check three things: that the generated documents
are in date, that the wording says what the developer intends it to say, and
that the interface actually offers it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from PySide6.QtWidgets import QPushButton, QTabWidget, QTextBrowser

from pdf_studio.legal import documents
from pdf_studio.legal.inventory import INVENTORY
from pdf_studio.legal.texts import (
    CONTACT_EMAIL,
    LICENSING,
    PRIVACY,
    TERMS,
    THIRD_PARTY_NOTICES,
)
from pdf_studio.ui.dialogs import AboutDialog, LegalDialog

ROOT = Path(__file__).resolve().parents[1]


def _flat(text: str) -> str:
    """Lower-case the text and collapse whitespace, so line wrapping in the
    Markdown source cannot break a phrase assertion."""

    return re.sub(r"\s+", " ", text.lower())


# --------------------------------------------------------------------- documents
def test_the_generated_documents_are_in_date():
    """The Markdown under docs/ must match the canonical text.

    A forgotten regeneration would ship two different versions of the terms.
    """

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "render_legal_docs.py"), "--check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_every_document_is_reachable_and_non_empty():
    found = documents()
    assert [doc.key for doc in found] == [
        "terms",
        "privacy",
        "licensing",
        "third-party-notices",
    ]
    for doc in found:
        assert doc.title
        assert len(doc.body) > 500
        assert doc.body.lstrip().startswith("# ")


def test_the_documents_are_published_without_draft_or_lawyer_disclaimers():
    for body in (TERMS, PRIVACY, LICENSING, THIRD_PARTY_NOTICES):
        assert "draft" not in body.lower()
        assert "lawyer" not in body.lower()
        assert "legal review" not in body.lower()
        assert '(the "developer")' not in body
    for body in (TERMS, PRIVACY, LICENSING):
        assert "- **Developer:** Sandeep Lohani\n" in body

def test_the_public_support_email_is_consistent_everywhere():
    expected = "osdev.admin@gmail.com"
    assert CONTACT_EMAIL == expected
    assert ".invalid" not in CONTACT_EMAIL
    for body in (TERMS, PRIVACY, LICENSING, THIRD_PARTY_NOTICES):
        assert expected in body
    assert expected in (ROOT / "NOTICE").read_text(encoding="utf-8")


def test_the_terms_grant_the_agpl_rights_plainly():
    lowered = TERMS.lower()
    assert "gnu affero general public license" in lowered
    assert "agpl-3.0" in lowered
    # The four rights a user actually cares about.
    assert "run the unmodified application" in lowered
    assert "study how it works" in lowered
    assert "redistribute" in lowered
    # The obligations that come with a binary release.
    assert "pass on the licence" in lowered
    assert "mark your changes" in lowered
    assert "offer the source" in lowered
    assert "corresponding source" in lowered
    assert "no warranty" in lowered
    assert "limitation of liability" in lowered
    # The licence must never be used to take away what the AGPL grants.
    assert "written permission" not in lowered
    assert "you must not" not in lowered


def test_the_terms_do_not_forbid_what_the_agpl_grants():
    """Nothing may be phrased as a restriction the licence does not allow."""

    lowered = _flat(TERMS)
    for forbidden in (
        "non-exclusive",
        "non-transferable",
        "revocable licence",
        "you must not copy",
        "you must not modify",
        "reverse engineer, or otherwise attempt",
        "indemnify",
        "termination",
    ):
        assert forbidden not in lowered, forbidden


def test_the_terms_name_the_remote_network_interaction_condition():
    lowered = _flat(TERMS)
    assert "remote network interaction" in lowered
    assert "section 13" in lowered


def test_the_licensing_policy_states_the_resolution_plainly():
    lowered = _flat(LICENSING)
    assert "gnu affero general public license" in lowered
    assert "agpl-3.0-only" in lowered
    # The decision itself, and why.
    assert "pymupdf" in lowered
    assert "artifex" in lowered
    assert "route 2 was chosen" in lowered
    assert "every published binary must point at the source" in lowered
    # What a redistributor owes.
    assert "mark your changes" in lowered
    assert "designated place at no charge" in lowered
    assert "release note names the tag" in lowered
    # The engine replacement option stays on the table for the future.
    assert "replace pymupdf" in lowered or "pymupdf is removed" in lowered


def test_the_privacy_notice_promises_local_processing_only():
    lowered = PRIVACY.lower()
    assert "no analytics" in lowered
    assert "no telemetry" in lowered
    assert "ocr runs on your own device" in lowered
    assert "does not make network requests" in lowered
    assert "settings.ini" in lowered
    assert "library.db" in lowered


def test_the_notices_name_the_components_that_carry_a_licence_obligation():
    lowered = THIRD_PARTY_NOTICES.lower()
    for name in ("pymupdf", "pyside6", "tesseract", "leptonica", "rapidocr"):
        assert name in lowered
    # The notices must not describe the project itself as proprietary.
    assert "proprietary" not in lowered
    assert "gnu affero general public license" in lowered


# --------------------------------------------------------------------- inventory
def test_the_inventory_covers_the_components_that_matter():
    names = {item.name for item in INVENTORY}
    for required in (
        "PyMuPDF",
        "PySide6-Essentials",
        "Tesseract OCR",
        "Leptonica",
        "rapidocr-onnxruntime",
        "onnxruntime",
        "Pillow",
        "Lucide icons",
    ):
        assert required in names


def test_every_inventoried_component_states_its_obligation():
    for item in INVENTORY:
        assert item.license, item.name
        assert item.obligation, item.name
        assert item.role, item.name
        assert item.project, item.name


def test_pymupdf_is_flagged_as_the_release_blocker():
    pymupdf = next(item for item in INVENTORY if item.name == "PyMuPDF")
    assert "AGPL" in pymupdf.license
    assert "Artifex" in pymupdf.license
    assert pymupdf.shipped is True
    assert "LICENSING.md" in pymupdf.obligation


def test_qt_is_flagged_with_the_lgpl_obligations():
    qt = next(item for item in INVENTORY if item.name == "PySide6-Essentials")
    assert "LGPL-3.0" in qt.license
    lowered = qt.obligation.lower()
    assert "dynamically linked" in lowered
    assert "reverse engineering" in lowered
    assert "source" in lowered


# ------------------------------------------------------------------------ licence
def test_the_licence_file_is_the_unmodified_agpl_text():
    """A public binary release must carry the verbatim licence."""

    licence = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in licence
    assert "Version 3, 19 November 2007" in licence
    # The clauses that actually govern a binary release.
    for clause in (
        "5. Conveying Modified Source Versions",
        "6. Conveying Non-Source Forms",
        "10. Automatic Licensing of Downstream Recipients",
        "13. Remote Network Interaction",
        "15. Disclaimer of Warranty",
        "16. Limitation of Liability",
    ):
        assert clause in licence
    assert "Corresponding Source" in licence
    assert "NO WARRANTY FOR THE PROGRAM" in licence


def test_the_notice_file_names_the_copyright_and_the_source_route():
    """AGPL-3.0 section 6(d) needs a usable, no-charge source offer."""

    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    lowered = _flat(notice)
    assert "sandeep lohani" in lowered
    assert "all rights reserved" in lowered
    assert "without any warranty" in lowered
    assert "corresponding source" in lowered
    assert "agpl-3.0 section 6" in lowered
    assert "no charge" in lowered or "free of charge" in lowered
    # The source must be findable from the notice alone.
    assert "source code (tar.gz)" in lowered
    assert "tag" in lowered


def test_the_licence_grants_no_trademark_rights():
    """The AGPL grants no trade mark rights: the NOTICE has to say so."""

    notice = _flat((ROOT / "NOTICE").read_text(encoding="utf-8"))
    assert "trade mark" in notice
    assert "no rights to use them" in notice


def test_the_python_metadata_declares_agpl():
    toml = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = "AGPL-3.0-only"' in toml
    assert "LicenseRef-Proprietary" not in toml


def test_the_lgpl_rights_of_qt_are_preserved():
    """Nothing may forbid the debugging modifications LGPL-3.0 requires."""

    for name in ("LICENSE", "NOTICE"):
        text = _flat((ROOT / name).read_text(encoding="utf-8"))
        assert "without any warranty" in text or "no warranty" in text
    # The AGPL text itself is the only licence document; it does not restrict
    # reverse engineering anywhere, so Qt's position is safe by construction.
    licence = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "reverse engineer" not in licence.lower()


# -------------------------------------------------------------------- interface
def test_the_legal_dialog_shows_every_document(qtbot):
    dialog = LegalDialog()
    qtbot.addWidget(dialog)

    tabs = dialog.findChild(QTabWidget)
    assert tabs is not None
    assert [tabs.tabText(i) for i in range(tabs.count())] == [
        "Terms of Use",
        "Privacy Notice",
        "Licensing Policy",
        "Third-Party Notices",
    ]
    for index in range(tabs.count()):
        browser = tabs.widget(index)
        assert isinstance(browser, QTextBrowser)
        assert len(browser.toPlainText()) > 500


def test_the_legal_dialog_shows_the_licence_rights(qtbot):
    """The most important rule must be visible in the interface."""

    dialog = LegalDialog()
    qtbot.addWidget(dialog)

    tabs = dialog.findChild(QTabWidget)
    terms = tabs.widget(0).toPlainText().lower()
    assert "gnu affero general public license" in _flat(terms)
    assert "corresponding source" in _flat(terms)


def test_the_about_dialog_offers_the_legal_documents(qtbot):
    dialog = AboutDialog()
    qtbot.addWidget(dialog)

    labels = [
        button.text()
        for button in dialog.findChildren(QPushButton)
    ]
    assert any("licences" in label for label in labels)


def test_the_help_menu_has_a_legal_entry(qtbot):
    from pdf_studio.ui.main_window import MainWindow

    window = MainWindow()
    qtbot.addWidget(window)

    assert window.act_legal.text() == "Legal & licences…"
