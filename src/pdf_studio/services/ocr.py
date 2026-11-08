"""Local OCR pipeline.

The default engine is RapidOCR running on ONNX Runtime. Both its recognition
models and the runtime are installed with the application, so a scanned PDF does
not need a cloud service or a separate Tesseract installation. Tesseract remains
a supported optional backend when its command-line executable, language data and
``pytesseract`` are present.

Recognition happens in a background task. This module only returns plain data and
never touches Qt widgets.
"""

from __future__ import annotations

import io
import logging
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from importlib.util import find_spec

from pdf_studio.core.errors import PdfOperationError
from pdf_studio.core.types import OcrLine
from pdf_studio.engines.pymupdf_engine import PdfEngineDocument

_LOG = logging.getLogger("pdf_studio.ocr")
_MIN_CONFIDENCE = 0.28
_MIN_TEXT_CHARS = 40


@dataclass(frozen=True)
class _RawLine:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    confidence: float = 0.0


@lru_cache(maxsize=1)
def _tesseract_languages() -> frozenset[str]:
    binary = shutil.which("tesseract")
    if not binary:
        return frozenset()
    try:
        proc = subprocess.run(
            [binary, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=8,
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
    if not shutil.which("tesseract"):
        return False
    if find_spec("pytesseract") is None:
        return False
    return "eng" in _tesseract_languages()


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
    "ocr_available",
    "ocr_engine_label",
    "ocr_pdf_copy",
    "rapidocr_available",
    "tesseract_available",
]
