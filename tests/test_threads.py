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

"""Regression tests for the background thread ownership fixes.

A ``QThread`` that is destroyed while it is still running aborts the whole
process. The search and render workers are therefore owned by the application
and deleted only after they have stopped. These tests exercise the paths that
used to abort: a controller that is dropped while its worker is busy, and a
render service that is stopped while a render is in flight.
"""

from __future__ import annotations

import gc

from pdf_studio.services.render import RenderService
from pdf_studio.services.search import SearchController, SearchSource
from pdf_studio.services.threads import thread_owner


def test_search_controller_can_be_dropped_while_the_worker_runs(samples_dir, qtbot):
    """Dropping the controller must not abort the process."""
    controller = SearchController()
    controller.start(SearchSource(path=str(samples_dir / "welcome.pdf")), "the")
    thread = controller._thread
    assert thread is not None

    del controller
    gc.collect()
    qtbot.wait(60)

    # The worker owns itself now; it may still be winding down, but it must
    # never be destroyed while it is running.
    if thread.isRunning():
        thread.cancel()
        thread.wait(5000)
    assert not thread.isRunning()


def test_search_controller_cancel_waits_for_the_worker(samples_dir, qtbot):
    controller = SearchController()
    controller.start(SearchSource(path=str(samples_dir / "welcome.pdf")), "the")
    thread = controller._thread
    controller.cancel()
    assert controller._thread is None
    if thread is not None:
        assert not thread.isRunning()


def test_search_worker_is_reaped_only_after_it_stops(samples_dir, qtbot):
    controller = SearchController()
    controller.start(SearchSource(path=str(samples_dir / "welcome.pdf")), "the")
    thread = controller._thread
    assert thread is not None
    controller.cancel()
    qtbot.wait(120)
    # The reaper deleted the thread object after it stopped, so touching it
    # raises RuntimeError instead of aborting the process.
    try:
        running = thread.isRunning()
    except RuntimeError:
        running = False
    assert not running


def test_render_service_can_be_stopped_while_rendering(qtbot):
    service = RenderService()
    data = b"%PDF-1.4\n"
    service.set_document(data, 0)
    service.request(0, 1.0, 1.0)
    service.stop()
    assert service._stopped


def test_render_service_survives_being_dropped(qtbot):
    service = RenderService()
    service.set_document(b"%PDF-1.4\n", 0)
    del service
    gc.collect()
    qtbot.wait(40)


def test_thread_owner_is_the_application(qapp):
    controller = SearchController()
    owner = thread_owner(controller)
    assert owner is qapp
    assert owner is not controller
