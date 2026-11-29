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

"""Tests for the optional Tesseract backend and the runtime locator.

The locator tests always run: they only need a directory tree, never a real
Tesseract build. The backend tests are skipped when no usable Tesseract is
installed, so the suite stays green on a machine that only has RapidOCR.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

fitz = pytest.importorskip("pymupdf")

from pdf_studio.core.document import DocumentSession
from pdf_studio.services import tesseract_runtime as runtime_module
from pdf_studio.services.ocr import (
    ocr_available,
    ocr_engine_description,
    ocr_engine_label,
    recognise_pages,
    refresh_ocr_backends,
    tesseract_available,
    tesseract_runtime,
)

pytest.importorskip("pytesseract", reason="pytesseract is not installed")

REPO_ROOT = Path(__file__).resolve().parents[1]
STAGE_DIR = REPO_ROOT / "packaging" / "tesseract" / "stage"
STAGED_BINARY = STAGE_DIR / "bin" / ("tesseract.exe" if os.name == "nt" else "tesseract")


@pytest.fixture(scope="module", autouse=True)
def _prefer_staged_runtime():
    """Use the runtime built by ``build_tesseract.sh`` when there is one.

    The shared test configuration redirects ``PDF_STUDIO_HOME`` to a
    temporary directory, so the staged runtime is selected explicitly. The
    lookup cache is cleared because the language list is cached.
    """

    previous = os.environ.get("PDF_STUDIO_HOME")
    if STAGED_BINARY.is_file():
        os.environ["PDF_STUDIO_HOME"] = str(STAGE_DIR)
    refresh_ocr_backends()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("PDF_STUDIO_HOME", None)
        else:
            os.environ["PDF_STUDIO_HOME"] = previous
        refresh_ocr_backends()


# --------------------------------------------------------------------- locator
def _write_fake_runtime(root):
    """Create a directory tree that looks like a staged Tesseract runtime."""

    binary = root / "bin" / ("tesseract.exe" if os.name == "nt" else "tesseract")
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)

    tessdata = root / "share" / "tessdata"
    tessdata.mkdir(parents=True, exist_ok=True)
    (tessdata / "eng.traineddata").write_bytes(b"stub")
    return binary, tessdata


def _isolate(monkeypatch):
    """Hide every runtime except the one a test creates itself."""

    monkeypatch.setattr(runtime_module, "_system_binary", lambda: None)
    monkeypatch.setattr(runtime_module, "_system_tessdata_candidates", list)
    monkeypatch.setattr(runtime_module, "_checkout_stage_roots", list)
    monkeypatch.setattr(runtime_module, "_application_resource_roots", list)
    return monkeypatch


def test_override_root_is_searched_for_the_binary(tmp_path, monkeypatch):
    home = tmp_path / "home"
    binary, tessdata = _write_fake_runtime(home)
    _isolate(monkeypatch)
    monkeypatch.setenv("PDF_STUDIO_HOME", str(home))

    found = runtime_module.find_tesseract_binary()
    assert found is not None
    assert os.path.samefile(found, binary)

    found_tessdata = runtime_module.find_tesseract_tessdata()
    assert found_tessdata is not None
    assert os.path.samefile(found_tessdata, tessdata)


def test_nested_override_directory_is_searched(tmp_path, monkeypatch):
    home = tmp_path / "home"
    binary, _ = _write_fake_runtime(home / "tesseract")
    _isolate(monkeypatch)
    monkeypatch.setenv("PDF_STUDIO_HOME", str(home))

    found = runtime_module.find_tesseract_binary()
    assert found is not None
    assert os.path.samefile(found, binary)


def test_missing_runtime_reports_nothing(tmp_path, monkeypatch):
    _isolate(monkeypatch)
    monkeypatch.setenv("PDF_STUDIO_HOME", str(tmp_path / "empty"))
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)

    assert runtime_module.find_tesseract_binary() is None
    assert runtime_module.find_tesseract_tessdata() is None
    assert runtime_module.bundled_tesseract_dir() is None


def test_tessdata_prefix_environment_is_honoured(tmp_path, monkeypatch):
    tessdata = tmp_path / "tessdata"
    tessdata.mkdir()
    (tessdata / "eng.traineddata").write_bytes(b"stub")
    _isolate(monkeypatch)
    monkeypatch.setenv("TESSDATA_PREFIX", str(tessdata))
    monkeypatch.setenv("PDF_STUDIO_HOME", str(tmp_path / "empty"))

    found = runtime_module.find_tesseract_tessdata()
    assert found is not None
    assert os.path.samefile(found, tessdata)


def test_checkout_stage_is_used_without_an_environment_variable(monkeypatch):
    """A source checkout finds its own staged runtime."""

    _isolate(monkeypatch)
    monkeypatch.setattr(
        runtime_module,
        "_checkout_stage_roots",
        lambda: [STAGE_DIR],
    )
    monkeypatch.delenv("PDF_STUDIO_HOME", raising=False)
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)

    if not STAGED_BINARY.is_file():
        pytest.skip("no staged runtime was built in this checkout")

    found = runtime_module.find_tesseract_binary()
    assert found is not None
    assert os.path.samefile(found, STAGED_BINARY)


# --------------------------------------------------------------------- backend
def _tesseract_binary():
    return runtime_module.find_tesseract_binary()


@pytest.fixture(scope="module")
def tesseract_ready():
    """Skip the module's backend tests when Tesseract is not installed."""

    if not tesseract_available():
        pytest.skip("Tesseract is not available on this machine")
    return True


def test_tesseract_reports_its_version(tesseract_ready):
    binary = _tesseract_binary()
    assert binary is not None
    proc = subprocess.run(
        [binary, "--version"], capture_output=True, text=True, timeout=60
    )
    assert proc.returncode == 0
    assert "tesseract" in (proc.stdout + proc.stderr).lower()


def test_tesseract_can_load_the_english_language(tesseract_ready):
    binary = _tesseract_binary()
    assert binary is not None
    env = dict(os.environ)
    tessdata = runtime_module.find_tesseract_tessdata()
    if tessdata is not None:
        env["TESSDATA_PREFIX"] = str(tessdata)
    proc = subprocess.run(
        [binary, "--list-langs"], capture_output=True, text=True, timeout=60, env=env
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode == 0
    # A Leptonica build without TIFF support prints these on every run.
    assert "function not present" not in output
    assert "font pixa not made" not in output
    assert "eng" in output


def test_tesseract_is_offered_as_an_engine(tesseract_ready):
    assert ocr_available("tesseract")
    assert ocr_engine_label("tesseract") == "Tesseract"


def test_tesseract_description_names_the_version_and_source(tesseract_ready):
    """The interface must be able to show which build is really in use."""

    description = ocr_engine_description("tesseract")
    assert description.startswith("Tesseract")
    assert "5.5.1" in description

    runtime = tesseract_runtime()
    assert runtime.available is True
    assert runtime.version == "5.5.1"
    assert runtime.binary
    assert Path(runtime.binary).is_file()
    assert runtime.source in {"bundled", "override", "checkout", "system"}


def test_auto_description_names_the_engine_that_will_run(tesseract_ready):
    description = ocr_engine_description("auto")
    assert description
    assert "Tesseract" in description


def test_tesseract_recognises_a_scanned_page(samples_dir):
    if not tesseract_available():
        pytest.skip("Tesseract is not available on this machine")
    recognition = recognise_pages(
        (samples_dir / "scan-without-text.pdf").read_bytes(),
        [0],
        language="eng",
        dpi=200,
        preference="tesseract",
    )
    assert recognition.engine == "Tesseract"
    assert recognition.lines > 0
    assert recognition.pages_processed == 1
    text = " ".join(line.text for _page, lines in recognition.pages for line in lines)
    assert "Field notes" in text
    assert "site boundary before the survey" in text


def test_tesseract_in_session_ocr_supports_the_full_editing_flow(samples_dir):
    """Recognise, edit the visible scan, keep the reading order, undo it all."""

    if not tesseract_available():
        pytest.skip("Tesseract is not available on this machine")

    session = DocumentSession.open(samples_dir / "scan-without-text.pdf")
    try:
        result = session.run_ocr(preference="tesseract", dpi=200)
        assert result.pages_updated == 1
        assert result.lines > 0

        text = session.engine.page_text(0)
        assert "Field notes" in text
        assert session.is_modified

        page = session.engine._doc[0]
        span = None
        for block in page.get_text("dict", sort=True).get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for candidate in line.get("spans", []):
                    if str(candidate.get("text", "")).strip():
                        span = candidate
                        break
                if span is not None:
                    break
            if span is not None:
                break
        assert span is not None

        before = page.get_pixmap(dpi=150).samples
        bbox = span["bbox"]
        target = session.engine.text_span_at(
            0, (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        )
        assert target is not None
        assert session.replace_span(0, target, "CORRECTED BY TESSERACT") is True
        after = page.get_pixmap(dpi=150).samples
        assert after != before, "the visible scan was not corrected"

        edited = session.engine.page_text(0)
        assert "CORRECTED BY TESSERACT" in edited
        lines = [line for line in edited.splitlines() if line.strip()]
        assert lines[0] == "CORRECTED BY TESSERACT", "reading order was not preserved"

        assert session.undo() == "Edit text"
        assert "CORRECTED BY TESSERACT" not in session.engine.page_text(0)
        session.redo()
        assert "CORRECTED BY TESSERACT" in session.engine.page_text(0)

        session.undo()
        session.undo()
        assert session.engine.page_text(0).strip() == "", "OCR undo did not remove the layer"
    finally:
        session.close()


def test_tesseract_copy_workflow_writes_a_searchable_file(samples_dir, tmp_path):
    if not tesseract_available():
        pytest.skip("Tesseract is not available on this machine")

    from pdf_studio.services.ocr import ocr_pdf_copy

    source = tmp_path / "scan.pdf"
    shutil.copy2(samples_dir / "scan-without-text.pdf", source)
    output = tmp_path / "scan_ocr.pdf"
    output_path, updated = ocr_pdf_copy(
        source.read_bytes(),
        str(output),
        language="eng",
        dpi=200,
        preference="tesseract",
    )
    assert updated == 1
    assert output_path == str(output)
    assert output.exists()
    with fitz.open(output) as check:
        text = check[0].get_text()
    assert "Field notes" in text
