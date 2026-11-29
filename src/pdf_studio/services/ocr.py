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

"""Local OCR pipeline.

The default engine is RapidOCR running on ONNX Runtime. Both its recognition
models and the runtime are installed with the application, so a scanned PDF does
not need a cloud service or a separate Tesseract installation. Tesseract remains
a supported optional backend when its command-line executable, language data and
``pytesseract`` are present.

Recognition happens in a background task. This module only returns plain data and
never touches Qt widgets.

Two workflows are offered:

``ocr_pdf_copy``
    Writes a separate searchable copy, leaving the source untouched.
``ocr_pages_in_place``
    Adds the text layer to a live document engine so the recognised text can be
    edited straight away, with the visible scan corrected as well.
"""

from __future__ import annotations

import io
import logging
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.util import find_spec
from typing import Sequence

from pdf_studio.core.errors import PdfOperationError
from pdf_studio.core.types import TEXT_LAYER_MIN_CHARS, OcrLine
from pdf_studio.engines.pymupdf_engine import PdfEngineDocument

try:
    from pdf_studio.services.tesseract_runtime import (
        describe_tesseract,
        find_tesseract_binary,
        find_tesseract_tessdata,
    )
except Exception:  # pragma: no cover - the locator is optional at import time
    describe_tesseract = None
    find_tesseract_binary = None
    find_tesseract_tessdata = None

_LOG = logging.getLogger("pdf_studio.ocr")
_MIN_CONFIDENCE = 0.28
_MIN_TEXT_CHARS = TEXT_LAYER_MIN_CHARS


@dataclass(frozen=True)
class _RawLine:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float = 0.0


@dataclass(frozen=True)
class OcrPageResult:
    """What happened on one page during an OCR run."""

    page: int
    lines: int = 0
    inserted: int = 0
    confidence: float = 0.0
    skipped: bool = False
    error: str = ""


@dataclass(frozen=True)
class OcrRunResult:
    """The outcome of an OCR run across one or more pages."""

    pages_processed: int = 0
    pages_updated: int = 0
    lines: int = 0
    results: tuple[OcrPageResult, ...] = field(default_factory=tuple)

    @property
    def changed(self) -> bool:
        return self.pages_updated > 0


def _resolve_tesseract_binary() -> str | None:
    """Find the Tesseract executable, bundled first, then a system install."""
    if find_tesseract_binary is not None:
        try:
            found = find_tesseract_binary()
        except Exception:
            found = None
        if found:
            return found
    return shutil.which("tesseract")


@lru_cache(maxsize=1)
def _tesseract_languages() -> frozenset[str]:
    binary = _resolve_tesseract_binary()
    if not binary:
        return frozenset()
    env = dict(os.environ)
    if find_tesseract_tessdata is not None:
        try:
            tessdata = find_tesseract_tessdata()
        except Exception:
            tessdata = None
        if tessdata:
            env["TESSDATA_PREFIX"] = str(tessdata)
    try:
        proc = subprocess.run(
            [binary, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=8,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    if proc.returncode != 0:
        return frozenset()
    return frozenset(
        line.strip()
        for line in (proc.stdout + "\n" + proc.stderr).splitlines()
        if line.strip() and " " not in line.strip()
    )


def tesseract_available() -> bool:
    """Return whether the optional Tesseract CLI backend can be used."""
    if not _resolve_tesseract_binary():
        return False
    if find_spec("pytesseract") is None:
        return False
    return "eng" in _tesseract_languages()


def refresh_ocr_backends() -> None:
    """Forget cached engine lookups.

    The language list is cached because it costs a subprocess call. Clearing
    it lets the application notice a Tesseract installation that appeared
    after the program started, and lets a test point the locator at a
    different runtime.
    """
    _tesseract_languages.cache_clear()


def rapidocr_available() -> bool:
    """Return whether the bundled Python OCR engine is importable."""
    return (
        find_spec("rapidocr_onnxruntime") is not None
        and find_spec("onnxruntime") is not None
    )


def _engine_key(preference: str = "auto") -> str | None:
    preference = (preference or "auto").strip().lower()
    if preference == "tesseract":
        return "tesseract" if tesseract_available() else None
    if preference in ("rapidocr", "rapid", "rapidocr_onnxruntime"):
        return "rapidocr" if rapidocr_available() else None
    if tesseract_available():
        return "tesseract"
    if rapidocr_available():
        return "rapidocr"
    return None


def ocr_available(preference: str = "auto") -> bool:
    return _engine_key(preference) is not None


def ocr_engine_label(preference: str = "auto") -> str:
    """Human-readable name of the engine that will handle the next OCR run."""
    return {
        "tesseract": "Tesseract",
        "rapidocr": "RapidOCR",
    }.get(_engine_key(preference), "")


def ocr_engine_description(preference: str = "auto") -> str:
    """A fuller description of the engine, with its version when known.

    The interface shows this so the user can see exactly which OCR build will
    run, instead of taking "Tesseract" on trust.
    """
    key = _engine_key(preference)
    if key == "tesseract":
        runtime = _tesseract_runtime()
        if runtime.available:
            parts = ["Tesseract"]
            if runtime.version:
                parts.append(runtime.version)
            if runtime.source_label:
                parts.append(runtime.source_label)
            return " ".join(parts)
        return "Tesseract"
    if key == "rapidocr":
        return "RapidOCR (bundled, runs locally)"
    return ""


def _tesseract_runtime():
    """Return the resolved Tesseract runtime, or an empty one."""
    if describe_tesseract is None:
        return _EmptyRuntime
    try:
        return describe_tesseract()
    except Exception:
        return _EmptyRuntime


def tesseract_runtime():
    """Return the resolved Tesseract runtime.

    The interface uses this to show which executable and language data will
    be used, so the user can confirm that a real local build is in use.
    """
    return _tesseract_runtime()


class _EmptyRuntime:
    available = False
    version = ""
    source_label = ""
    binary = ""
    tessdata = ""


class _RapidOcrBackend:
    label = "RapidOCR"

    def __init__(self) -> None:
        self._engine = None

    def recognize(
        self,
        image: bytes,
        width: int,
        height: int,
        *,
        language: str,
        dpi: int,
    ) -> list[_RawLine]:
        del language, dpi
        if self._engine is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
            except Exception as exc:  # noqa: BLE001 - optional dependency
                raise PdfOperationError(
                    "RapidOCR could not be loaded. Reinstall the application's "
                    f"OCR dependencies and try again.\n\n{exc}"
                ) from exc
            try:
                self._engine = RapidOCR()
            except Exception as exc:  # noqa: BLE001
                raise PdfOperationError(
                    f"RapidOCR could not start: {exc}"
                ) from exc
        try:
            result, _elapsed = self._engine(image)
        except Exception as exc:  # noqa: BLE001
            raise PdfOperationError(f"RapidOCR failed on this page: {exc}") from exc

        lines: list[_RawLine] = []
        for item in result or []:
            if not isinstance(item, (list, tuple)) or len(item) < 3:
                continue
            box, raw_text, raw_score = item[0], item[1], item[2]
            text = " ".join(str(raw_text or "").split())
            if not text:
                continue
            try:
                score = float(raw_score)
            except (TypeError, ValueError):
                score = 0.0
            if score and score < _MIN_CONFIDENCE:
                continue
            try:
                points = [(float(point[0]), float(point[1])) for point in box]
            except (TypeError, ValueError, IndexError):
                continue
            if not points:
                continue
            xs = [point[0] for point in points]
            ys = [point[1] for point in points]
            x0 = max(0.0, min(float(width), min(xs)))
            y0 = max(0.0, min(float(height), min(ys)))
            x1 = max(0.0, min(float(width), max(xs)))
            y1 = max(0.0, min(float(height), max(ys)))
            if x1 <= x0 or y1 <= y0:
                continue
            lines.append(_RawLine(text, x0, y0, x1, y1, score))
        return lines


class _TesseractBackend:
    label = "Tesseract"

    def recognize(
        self,
        image: bytes,
        width: int,
        height: int,
        *,
        language: str,
        dpi: int,
    ) -> list[_RawLine]:
        try:
            import pytesseract
            from PIL import Image
        except Exception as exc:  # noqa: BLE001 - optional dependency
            raise PdfOperationError(
                f"Tesseract support is not installed: {exc}"
            ) from exc

        binary = _resolve_tesseract_binary()
        if binary:
            pytesseract.pytesseract.tesseract_cmd = binary
        if find_tesseract_tessdata is not None:
            try:
                tessdata = find_tesseract_tessdata()
            except Exception:
                tessdata = None
            if tessdata:
                os.environ.setdefault("TESSDATA_PREFIX", str(tessdata))

        lang = (language or "eng").strip() or "eng"
        available = _tesseract_languages()
        if lang not in available and lang.split("+")[0] not in available:
            raise PdfOperationError(
                f"Tesseract language data for “{lang}” is not installed. "
                "Install the matching traineddata file or choose English."
            )
        try:
            with Image.open(io.BytesIO(image)) as bitmap:
                data = pytesseract.image_to_data(
                    bitmap,
                    lang=lang,
                    config=f"--dpi {max(72, int(dpi))}",
                    output_type=pytesseract.Output.DICT,
                )
        except pytesseract.TesseractNotFoundError as exc:
            raise PdfOperationError(
                "The Tesseract command-line executable is not available."
            ) from exc
        except Exception as exc:  # noqa: BLE001
            raise PdfOperationError(f"Tesseract failed on this page: {exc}") from exc

        grouped: dict[
            tuple[int, int, int],
            list[tuple[int, str, float, float, float, float, float]],
        ] = {}
        texts = data.get("text", [])
        for index, raw_text in enumerate(texts):
            text = " ".join(str(raw_text or "").split())
            if not text:
                continue
            try:
                left = float(data["left"][index])
                top = float(data["top"][index])
                word_width = float(data["width"][index])
                word_height = float(data["height"][index])
                confidence = float(data["conf"][index])
                block = int(data["block_num"][index])
                paragraph = int(data["par_num"][index])
                line_number = int(data["line_num"][index])
                word_number = int(data["word_num"][index])
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            if confidence < 0:
                confidence = 0.0
            if confidence and confidence / 100.0 < _MIN_CONFIDENCE:
                continue
            grouped.setdefault((block, paragraph, line_number), []).append(
                (
                    word_number,
                    text,
                    left,
                    top,
                    left + word_width,
                    top + word_height,
                    confidence / 100.0 if confidence else 0.0,
                )
            )

        lines: list[_RawLine] = []
        for words in grouped.values():
            words.sort(key=lambda item: item[0])
            text = " ".join(word[1] for word in words)
            x0 = min(word[2] for word in words)
            y0 = min(word[3] for word in words)
            x1 = max(word[4] for word in words)
            y1 = max(word[5] for word in words)
            if x1 <= x0 or y1 <= y0:
                continue
            lines.append(
                _RawLine(
                    text,
                    max(0.0, min(float(width), x0)),
                    max(0.0, min(float(height), y0)),
                    max(0.0, min(float(width), x1)),
                    max(0.0, min(float(height), y1)),
                    sum(word[6] for word in words) / len(words),
                )
            )
        lines.sort(key=lambda line: (line.y0, line.x0))
        return lines


def _select_backend(preference: str = "auto") -> _RapidOcrBackend | _TesseractBackend:
    key = _engine_key(preference)
    if key == "tesseract":
        return _TesseractBackend()
    if key == "rapidocr":
        return _RapidOcrBackend()
    if (preference or "auto").strip().lower() == "tesseract":
        raise PdfOperationError(
            "Tesseract is not ready. Install the tesseract executable, English "
            "language data, and pytesseract, or choose RapidOCR in Preferences."
        )
    if (preference or "auto").strip().lower() in (
        "rapidocr",
        "rapid",
        "rapidocr_onnxruntime",
    ):
        raise PdfOperationError(
            "The bundled RapidOCR engine is not importable. Reinstall the "
            "application's OCR dependencies, or choose Tesseract in Preferences."
        )
    raise PdfOperationError(
        "No local OCR engine is available. Reinstall the application's OCR "
        "dependencies or install Tesseract with English language data."
    )


def _normalise(raw_lines: list[_RawLine], width: int, height: int) -> list[OcrLine]:
    if width <= 0 or height <= 0:
        return []
    lines: list[OcrLine] = []
    for line in raw_lines:
        x0 = max(0.0, min(1.0, line.x0 / width))
        y0 = max(0.0, min(1.0, line.y0 / height))
        x1 = max(0.0, min(1.0, line.x1 / width))
        y1 = max(0.0, min(1.0, line.y1 / height))
        if x1 - x0 <= 0.0005 or y1 - y0 <= 0.0005:
            continue
        lines.append(
            OcrLine(
                text=line.text,
                rect=(x0, y0, x1, y1),
                confidence=float(line.confidence),
            )
        )
    return lines


def _needs_ocr(text: str) -> bool:
    return len(" ".join(text.split())) < _MIN_TEXT_CHARS


def detect_ocr_pages(
    engine: PdfEngineDocument,
    *,
    pages: Sequence[int] | None = None,
) -> list[int]:
    """Return the pages that hold a scan with no usable text layer.

    A page qualifies when raster images cover most of it and it carries almost
    no extractable text. Pages that are born-digital are skipped even when
    they contain a picture, so a logo never triggers a pointless OCR run.
    """
    candidates = (
        list(range(engine.page_count)) if pages is None else [int(p) for p in pages]
    )
    selected: list[int] = []
    for index in candidates:
        if index < 0 or index >= engine.page_count:
            continue
        try:
            info = engine.page_image_info(index)
        except Exception:
            continue
        if info.needs_ocr:
            selected.append(index)
    return selected


def _recognise_page(
    engine: PdfEngineDocument,
    backend,
    index: int,
    *,
    language: str,
    dpi: int,
) -> tuple[int, float]:
    """Render one page, recognise it and insert the invisible text layer.

    Returns the number of inserted lines and the mean confidence.
    """
    image, width, height = engine.page_image_png(index, dpi=dpi)
    raw_lines = backend.recognize(image, width, height, language=language, dpi=dpi)
    lines = _normalise(raw_lines, width, height)
    inserted = engine.insert_ocr_lines(index, lines)
    confidence = sum(line.confidence for line in lines) / len(lines) if lines else 0.0
    return inserted, confidence


@dataclass(frozen=True)
class OcrRecognition:
    """Recognised lines for one or more pages, ready to be applied.

    The recognition runs against an immutable snapshot, so it can safely
    happen on a background thread. Applying the result to the open document is
    a separate, fast step that runs on the UI thread.
    """

    pages: tuple[tuple[int, tuple[OcrLine, ...]], ...] = field(default_factory=tuple)
    pages_processed: int = 0
    lines: int = 0
    confidence: float = 0.0
    engine: str = ""
    errors: tuple[str, ...] = field(default_factory=tuple)

    @property
    def changed(self) -> bool:
        return self.lines > 0


def recognise_pages(
    data: bytes,
    pages: Sequence[int] | None = None,
    *,
    language: str = "eng",
    dpi: int = 300,
    preference: str = "auto",
    force: bool = False,
    progress=None,
) -> OcrRecognition:
    """Recognise text in a document snapshot and return the recognised lines.

    The snapshot is never modified. This is the step that is expensive, so it
    is safe to run on a background thread.
    """
    backend = _select_backend(preference)
    copy = PdfEngineDocument(data=data)
    try:
        total = copy.page_count
        if pages is None:
            targets = list(range(total)) if force else detect_ocr_pages(copy)
        else:
            targets = [int(p) for p in pages if 0 <= int(p) < total]

        recognised: list[tuple[int, tuple[OcrLine, ...]]] = []
        errors: list[str] = []
        processed = 0
        line_total = 0
        confidence_total = 0.0
        for index in targets:
            if progress is not None:
                progress(
                    f"Recognising text with {backend.label}", index + 1, total
                )
            try:
                image, width, height = copy.page_image_png(index, dpi=dpi)
                raw_lines = backend.recognize(
                    image,
                    width,
                    height,
                    language=language,
                    dpi=dpi,
                )
            except PdfOperationError as exc:
                errors.append(f"Page {index + 1}: {exc}")
                _LOG.warning("OCR failed on page %s: %s", index + 1, exc)
                continue
            lines = _normalise(raw_lines, width, height)
            processed += 1
            if lines:
                recognised.append((index, tuple(lines)))
                line_total += len(lines)
                confidence_total += sum(line.confidence for line in lines)
        if processed == 0:
            raise PdfOperationError(
                "No pages were recognised. The selection may be empty, or the "
                "OCR engine could not read them."
            )
        if line_total == 0:
            raise PdfOperationError(
                "No text was recognised. The scan may be blank, or the selected "
                "OCR language may not match. Nothing was changed."
            )
        confidence = confidence_total / line_total if line_total else 0.0
        return OcrRecognition(
            pages=tuple(recognised),
            pages_processed=processed,
            lines=line_total,
            confidence=confidence,
            engine=backend.label,
            errors=tuple(errors),
        )
    finally:
        copy.close()


def apply_recognition(engine: PdfEngineDocument, recognition: OcrRecognition) -> int:
    """Insert recognised lines into a live document engine.

    This only writes text into the document, so it is quick enough to run on
    the UI thread. The engine tracks the inserted regions so a later edit can
    correct the visible scan.
    """
    inserted = 0
    for page, lines in recognition.pages:
        count = engine.insert_ocr_lines(page, lines)
        inserted += count
        _LOG.info(
            "OCR page %s used %s: %s lines inserted", page + 1, recognition.engine, count
        )
    return inserted


def ocr_pages_in_place(
    engine: PdfEngineDocument,
    *,
    pages: Sequence[int] | None = None,
    language: str = "eng",
    dpi: int = 300,
    preference: str = "auto",
    force: bool = False,
    progress=None,
) -> OcrRunResult:
    """Add an OCR text layer to a live document engine.

    The engine is modified in place so the recognised text can be edited
    straight away. The caller is responsible for undo history: the session
    wraps this call in its normal command path, so the run can be undone.

    When ``pages`` is omitted, only pages that are scans without a text layer
    are processed. With ``force`` set, the given pages are processed even when
    they already contain text.
    """
    backend = _select_backend(preference)
    total = engine.page_count
    if pages is None:
        targets = list(range(total)) if force else detect_ocr_pages(engine)
    else:
        targets = [int(p) for p in pages if 0 <= int(p) < total]
    results: list[OcrPageResult] = []
    processed = 0
    updated = 0
    line_total = 0
    for index in targets:
        if progress is not None:
            progress(f"Recognising text with {backend.label}", index + 1, total)
        try:
            inserted, confidence = _recognise_page(
                engine, backend, index, language=language, dpi=dpi
            )
        except PdfOperationError as exc:
            results.append(OcrPageResult(page=index, error=str(exc)))
            _LOG.warning("OCR failed on page %s: %s", index + 1, exc)
            continue
        processed += 1
        line_total += inserted
        if inserted:
            updated += 1
        results.append(
            OcrPageResult(
                page=index,
                lines=inserted,
                inserted=inserted,
                confidence=confidence,
            )
        )
        _LOG.info(
            "OCR page %s/%s used %s: %s lines inserted",
            index + 1,
            total,
            backend.label,
            inserted,
        )
    if processed == 0:
        raise PdfOperationError(
            "No scanned pages without a text layer were found. Nothing was recognised."
        )
    if updated == 0:
        raise PdfOperationError(
            "No text was recognised. The scan may be blank, or the selected "
            "OCR language may not match. The document was not changed."
        )
    return OcrRunResult(
        pages_processed=processed,
        pages_updated=updated,
        lines=line_total,
        results=tuple(results),
    )


def ocr_pdf_copy(
    data: bytes,
    output_path: str,
    *,
    language: str = "eng",
    dpi: int = 300,
    preference: str = "auto",
    skip_existing: bool = True,
    progress=None,
) -> tuple[str, int]:
    """Add an invisible OCR text layer to an image-only PDF copy.

    The source bytes are never mutated. The output is only written after at
    least one page has received recognised text, so an unavailable engine or a
    blank scan cannot leave a misleading empty OCR copy behind.
    """
    copy = PdfEngineDocument(data=data)
    try:
        backend = _select_backend(preference)
        total = copy.page_count
        recognised_pages = 0
        updated = 0
        for index in range(total):
            existing = copy.page_text(index).strip()
            if skip_existing and not _needs_ocr(existing):
                if progress is not None:
                    progress("Skipping pages that already have text", index + 1, total)
                continue
            if progress is not None:
                progress(f"Recognising text with {backend.label}", index + 1, total)
            image, width, height = copy.page_image_png(index, dpi=dpi)
            raw_lines = backend.recognize(
                image,
                width,
                height,
                language=language,
                dpi=dpi,
            )
            lines = _normalise(raw_lines, width, height)
            inserted = copy.insert_ocr_lines(index, lines)
            recognised_pages += 1
            if inserted:
                updated += 1
            _LOG.info(
                "OCR page %s/%s used %s: %s lines inserted",
                index + 1,
                total,
                backend.label,
                inserted,
            )
        if recognised_pages == 0:
            raise PdfOperationError(
                "Every page already has a searchable text layer. No OCR copy was written."
            )
        if updated == 0:
            raise PdfOperationError(
                "No text was recognised. The scan may be blank, or the selected "
                "OCR language may not match. No OCR copy was written."
            )
        copy.save_to(output_path)
        return output_path, updated
    finally:
        copy.close()


__all__ = [
    "OcrPageResult",
    "OcrRecognition",
    "OcrRunResult",
    "apply_recognition",
    "detect_ocr_pages",
    "ocr_available",
    "ocr_engine_description",
    "ocr_engine_label",
    "ocr_pages_in_place",
    "ocr_pdf_copy",
    "rapidocr_available",
    "recognise_pages",
    "refresh_ocr_backends",
    "tesseract_available",
    "tesseract_runtime",
]
