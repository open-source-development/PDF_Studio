"""Background thread ownership helpers.

Two Qt rules cause hard crashes in a desktop application:

* A ``QThread`` that is destroyed while it is still running aborts the
  process, so a worker thread must never be owned by a widget that can be
  closed while the worker is busy.
* Connecting ``QThread.finished`` directly to ``deleteLater`` is only safe
  when the thread object lives in the thread that runs it. When the object is
  owned by another thread, the deferred delete can be processed while the
  worker is still winding down, which aborts the process as well.

The helpers here keep worker threads owned by the application, and delete
them only after they have really stopped.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QObject, QThread, Qt, Slot


class ThreadReaper(QObject):
    """Deletes one finished worker thread once it has really stopped."""

    def __init__(self, thread: QThread, parent=None) -> None:
        super().__init__(parent)
        self._thread = thread

    @Slot()
    def reap(self) -> None:
        thread = self._thread
        if thread is None:
            return
        try:
            thread.wait()
            thread.deleteLater()
        except RuntimeError:
            # The thread object was already deleted.
            pass


def thread_owner(fallback: QObject) -> QObject:
    """Return an owner for worker threads that outlives the calling widget."""
    return QCoreApplication.instance() or fallback


def reap_on_finish(thread: QThread, owner: QObject) -> ThreadReaper:
    """Schedule *thread* for deletion once it has stopped.

    The connection is queued so the deletion runs in the owner's thread, and
    the worker is waited for before it is deleted.
    """
    reaper = ThreadReaper(thread, owner)
    thread.finished.connect(reaper.reap, Qt.ConnectionType.QueuedConnection)
    return reaper
