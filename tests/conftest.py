"""Shared test configuration.

Application state is redirected before any ``pdf_studio`` module is imported so
tests never touch a real user's recents, settings, or window geometry. Qt runs
offscreen for the same reason.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "samples"
TEST_HOME = Path(tempfile.mkdtemp(prefix="pdf-studio-test-home-"))

os.environ["PDF_STUDIO_HOME"] = str(TEST_HOME)
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false")


@pytest.fixture(scope="session", autouse=True)
def _application_theme(qapp):
    """Apply the production stylesheet to the pytest-qt application."""
    from pdf_studio.theme import apply_theme

    apply_theme(qapp, "light")
    yield
    apply_theme(qapp, "light")


@pytest.fixture
def samples_dir() -> Path:
    return SAMPLES


@pytest.fixture
def sample_copy(tmp_path):
    """Copy one of the synthetic samples into a writable directory."""

    def copy(name: str, target_name: str | None = None) -> Path:
        source = SAMPLES / name
        if not source.exists():
            raise FileNotFoundError(source)
        destination = tmp_path / (target_name or name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        return destination

    return copy


@pytest.fixture
def session_for(sample_copy):
    """Open a document session from a copied sample and close it afterwards."""
    from pdf_studio.core.document import DocumentSession

    sessions: list[DocumentSession] = []

    def open_session(name: str, *, editable: bool = True):
        path = sample_copy(name) if editable else SAMPLES / name
        session = DocumentSession.open(path)
        sessions.append(session)
        return session

    yield open_session

    for session in sessions:
        session.close()
