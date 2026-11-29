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

"""Crash-recovery, external-change, and recovery UI contract tests."""

from __future__ import annotations

import os
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from pdf_studio.core.document import DocumentSession
from pdf_studio.core.errors import PdfPasswordRequired
from pdf_studio.core.types import Metadata
from pdf_studio.services.conversions import protect_copy
from pdf_studio.storage.recovery import RecoveryStore
from pdf_studio.storage.recent import RecentStore
from pdf_studio.storage.settings import Settings
from pdf_studio.ui.dialogs import RecoveryDialog
from pdf_studio.ui.main_window import MainWindow


def test_recovery_store_round_trip_and_removal(tmp_path):
    store = RecoveryStore(tmp_path / "recovery")
    data = b"%PDF-1.7\nrecovery snapshot\n"
    entry = store.save(
        "entry-one",
        data,
        display_name="notes.pdf",
        source_path="/tmp/notes.pdf",
        page_count=3,
        encrypted=False,
        source_mtime_ns=123,
        source_size=456,
    )
    assert entry.snapshot_path.read_bytes() == data
    assert entry.source_mtime_ns == 123
    assert entry.source_size == 456

    listed = store.list()
    assert len(listed) == 1
    assert listed[0].display_name == "notes.pdf"
    assert listed[0].page_count == 3
    assert store.data(listed[0]) == data

    store.remove(entry.key)
    assert store.list() == []
    assert not entry.snapshot_path.exists()


def test_recovery_store_ignores_broken_and_expired_entries(tmp_path):
    store = RecoveryStore(tmp_path / "recovery", max_age_days=7)
    store.save("fresh", b"%PDF-1.7\nfresh\n", display_name="fresh.pdf")
    old = store.save(
        "old",
        b"%PDF-1.7\nold\n",
        display_name="old.pdf",
        now=time.time() - 8 * 86400,
    )
    broken = store.directory / "broken.json"
    broken.write_text("{not json", encoding="utf-8")

    listed = store.list()
    assert [entry.key for entry in listed] == ["fresh"]
    assert not old.snapshot_path.exists()
    assert broken.exists()  # malformed files are ignored, not deleted blindly


def test_session_recover_keeps_source_and_modified_state(sample_copy):
    path = sample_copy("welcome.pdf")
    session = DocumentSession.open(path)
    try:
        session.set_metadata(Metadata(title="Recovered title"))
        snapshot = session.encrypted_snapshot()
        signature = session.disk_signature
    finally:
        session.close()

    recovered = DocumentSession.recover(
        snapshot,
        source_path=str(path),
        disk_signature=signature,
    )
    try:
        assert recovered.is_modified
        assert not recovered.is_untitled
        assert recovered.path == path.resolve()
        assert recovered.display_name == "welcome.pdf"
        assert recovered.metadata().title == "Recovered title"
        assert recovered.source_status() == "ok"
    finally:
        recovered.close()


def test_encrypted_recovery_requires_the_password(sample_copy, tmp_path):
    source = sample_copy("welcome.pdf")
    protected = tmp_path / "protected.pdf"
    protect_copy(
        source.read_bytes(),
        str(protected),
        user_password="secret",
        owner_password="secret",
    )

    session = DocumentSession.open(protected, password="secret")
    try:
        session.set_metadata(Metadata(title="Encrypted recovery"))
        snapshot = session.encrypted_snapshot()
        signature = session.disk_signature
    finally:
        session.close()

    try:
        DocumentSession.recover(
            snapshot,
            source_path=str(protected),
            disk_signature=signature,
        )
    except PdfPasswordRequired:
        pass
    else:
        raise AssertionError("Encrypted recovery must ask for the password")

    recovered = DocumentSession.recover(
        snapshot,
        source_path=str(protected),
        password="secret",
        disk_signature=signature,
    )
    try:
        assert recovered.is_encrypted
        assert recovered.is_modified
        assert recovered.metadata().title == "Encrypted recovery"
        saved = tmp_path / "recovered-saved.pdf"
        recovered.save_as(saved)
    finally:
        recovered.close()

    reopened = DocumentSession.open(saved, password="secret")
    try:
        assert reopened.is_encrypted
        assert reopened.metadata().title == "Encrypted recovery"
        assert "PDF STUDIO" in reopened.page_text(0)
    finally:
        reopened.close()


def test_external_change_detection_and_reload(sample_copy):
    path = sample_copy("welcome.pdf")
    original = path.read_bytes()
    session = DocumentSession.open(path)
    try:
        session.set_metadata(Metadata(title="Unsaved in-memory title"))
        assert session.source_status() == "ok"

        # Simulate another process touching the source without changing content.
        os.utime(path, (time.time() + 5, time.time() + 5))
        assert session.source_status() == "changed"

        # Reload discards the in-memory edit and adopts the file on disk.
        path.write_bytes(original)
        session.reload_from_disk()
        assert session.source_status() == "ok"
        assert not session.is_modified
        assert session.metadata().title != "Unsaved in-memory title"
    finally:
        session.close()


def test_recovery_dialog_lists_and_selects_entries(tmp_path, qtbot):
    store = RecoveryStore(tmp_path / "recovery")
    first = store.save("first", b"%PDF-1.7\nfirst\n", display_name="first.pdf", page_count=1)
    second = store.save("second", b"%PDF-1.7\nsecond\n", display_name="second.pdf", page_count=2)
    dialog = RecoveryDialog(store.list())
    qtbot.addWidget(dialog)
    dialog.show()

    assert dialog.list.count() == 2
    assert set(dialog.selected_keys()) == {first.key, second.key}
    dialog.list.item(0).setCheckState(Qt.Unchecked)
    assert len(dialog.selected_keys()) == 1
    assert dialog.list.item(0).data(Qt.UserRole) in {first.key, second.key}
    dialog.reject()


def test_main_window_recovers_an_unsaved_entry(qtbot, sample_copy, tmp_path, monkeypatch):
    settings = Settings()
    recovery = RecoveryStore(tmp_path / "recovery")
    first_recent = RecentStore(tmp_path / "first-library.db", limit=8)
    window = MainWindow(settings=settings, recent=first_recent, recovery=recovery)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    workspace = None
    try:
        workspace = window.open_path(str(sample_copy("welcome.pdf")))
        assert workspace is not None
        workspace.session.set_metadata(Metadata(title="Recover me"))
        window._write_recovery(workspace)
        timer = window._recovery_timers.pop(workspace, None)
        if timer is not None:
            timer.stop()
        entry = recovery.list()[0]

        # Simulate a crash: stop the document services but leave the entry.
        window._workspaces.clear()
        window.center_stack.removeWidget(workspace)
        workspace.stop()
        workspace.session.close()
        window.hide()
    finally:
        first_recent.close()

    second_recent = RecentStore(tmp_path / "second-library.db", limit=8)
    second = MainWindow(settings=settings, recent=second_recent, recovery=recovery)
    qtbot.addWidget(second)
    second.show()
    qtbot.wait(10)
    monkeypatch.setattr(RecoveryDialog, "exec", lambda self: QDialog.Accepted)
    monkeypatch.setattr(RecoveryDialog, "selected_keys", lambda self: [entry.key])
    try:
        second.offer_recovery()
        assert len(second._workspaces) == 1
        recovered = second._workspaces[0]
        assert recovered.session.is_modified
        assert recovered.session.metadata().title == "Recover me"
        assert recovery.list() == []
    finally:
        second._cancel_search(clear_ui=True)
        second._confirm_close = lambda _workspace: True
        for workspace in list(second._workspaces):
            second._clear_recovery(workspace)
            workspace.stop()
            workspace.session.close()
            second._workspaces.remove(workspace)
            second.center_stack.removeWidget(workspace)
        second.hide()
        second_recent.close()


def test_main_window_writes_and_clears_recovery(qtbot, sample_copy, tmp_path, monkeypatch):
    settings = Settings()
    recent = RecentStore(tmp_path / "library.db", limit=8)
    recovery = RecoveryStore(tmp_path / "recovery")
    window = MainWindow(settings=settings, recent=recent, recovery=recovery)
    qtbot.addWidget(window)
    window.show()
    qtbot.wait(10)
    try:
        workspace = window.open_path(str(sample_copy("welcome.pdf")))
        assert workspace is not None
        workspace.session.set_metadata(Metadata(title="Unsaved recovery title"))
        window._write_recovery(workspace)

        entries = recovery.list()
        assert len(entries) == 1
        assert entries[0].display_name == "welcome.pdf"
        assert entries[0].page_count == workspace.session.page_count

        # Saving the document removes the recovery copy.
        monkeypatch.setattr(window, "_confirm_external_save", lambda _workspace: True)
        assert window._save_workspace(workspace)
        assert recovery.list() == []
        assert not workspace.session.is_modified
    finally:
        window._cancel_search(clear_ui=True)
        for workspace in list(window._workspaces):
            window._clear_recovery(workspace)
            workspace.stop()
            workspace.session.close()
        window.hide()
        recent.close()
