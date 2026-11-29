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

"""Background-safe conversion workflows.

The UI captures an immutable document snapshot on the UI thread and hands it to
these functions through :class:`BackgroundTask`. A conversion therefore never
touches the live editing session or races the renderer.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from pdf_studio.core.errors import PdfOperationError
from pdf_studio.engines.pymupdf_engine import (
    PdfEngineDocument,
    compress_data,
    images_to_pdf,
    merge_files,
    office_to_pdf,
    pdf_to_images_data,
)
from pdf_studio.services.ocr import ocr_pdf_copy, tesseract_available


def merge_pdfs(paths: list[str], output: str) -> int:
    return merge_files(paths, output)


def create_pdf_from_images(images: list[str], output: str, page_size: str) -> int:
    return images_to_pdf(images, output, page_size=page_size)


def export_page_images(
    data: bytes,
    stem: str,
    output_dir: str,
    *,
    fmt: str = "png",
    dpi: int = 150,
    progress=None,
) -> list[str]:
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    def callback(done: int, total: int) -> None:
        if progress is not None:
            progress("Rendering pages", done, total)

    return pdf_to_images_data(
        data,
        output_dir,
        fmt=fmt,
        dpi=dpi,
        page_callback=callback,
        stem=stem,
    )


def export_text(data: bytes, stem: str, output_path: str, progress=None) -> str:
    copy = PdfEngineDocument(data=data)
    try:
        chunks: list[str] = []
        for page in range(copy.page_count):
            chunks.append(f"\n\n===== Page {page + 1} =====\n\n")
            chunks.append(copy.page_text(page))
            if progress is not None:
                progress("Extracting text", page + 1, copy.page_count)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        Path(output_path).write_text("".join(chunks), encoding="utf-8")
        return output_path
    finally:
        copy.close()


def split_copy(
    data: bytes,
    ranges: list[tuple[int, int]],
    output_dir: str,
    prefix: str,
    progress=None,
) -> list[str]:
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    copy = PdfEngineDocument(data=data)
    try:
        return copy.split(ranges, output_dir, prefix)
    finally:
        copy.close()


def compress_copy(
    data: bytes,
    output_path: str,
    preset: str = "balanced",
    progress=None,
) -> tuple[int, int]:
    return compress_data(data, output_path, preset=preset)


def protect_copy(
    data: bytes,
    output_path: str,
    *,
    user_password: str | None = None,
    owner_password: str | None = None,
    permissions: int = 4095,
    encryption: str = "aes256",
    progress=None,
) -> str:
    """Write a protected (or unprotected) copy without touching the open session.

    ``user_password`` controls opening the document. ``owner_password``
    controls permission changes and defaults to the user password when omitted.
    A permission-only PDF can be produced by leaving ``user_password`` empty
    and supplying an owner password.
    """
    copy = PdfEngineDocument(data=data)
    try:
        if progress is not None:
            progress("Encrypting copy" if user_password or owner_password else "Writing copy", 0, 1)
        copy.save_to(
            output_path,
            user_password=user_password or None,
            owner_password=owner_password or user_password or None,
            permissions=permissions,
            encryption=encryption,
        )
    finally:
        copy.close()
    if progress is not None:
        progress("Protected copy written", 1, 1)
    return output_path


def inspect_pdf_security(path: str, password: str | None = None):
    """Return the cached security description and page count for a PDF.

    Raises :class:`PdfPasswordRequired` when the document needs a password.
    The source file is opened read-only and is never modified.
    """
    copy = PdfEngineDocument(path=path, password=password)
    try:
        return copy.security_info(), copy.page_count
    finally:
        copy.close()


def decrypt_copy(
    source_path: str,
    output_path: str,
    *,
    password: str | None = None,
    clean_metadata: bool = False,
    progress=None,
) -> str:
    """Write an unprotected copy of a PDF when the password is known.

    The source is never modified. A wrong or missing password raises
    :class:`PdfPasswordRequired` before any output is written.
    """
    source = Path(source_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if source == target:
        raise PdfOperationError(
            "Choose a different output file; the source cannot be overwritten."
        )
    if progress is not None:
        progress("Unlocking PDF", 0, 3)
    copy = PdfEngineDocument(path=str(source), password=password)
    try:
        if progress is not None:
            progress("Removing encryption", 1, 3)
        if clean_metadata:
            copy.clean_metadata()
        copy.save_to(str(target))
    finally:
        copy.close()
    check = PdfEngineDocument(path=str(target))
    try:
        if check.security_info().encrypted:
            raise PdfOperationError("The output is still encrypted; the unlock failed.")
    finally:
        check.close()
    if progress is not None:
        progress("Unprotected copy written", 3, 3)
    return str(target)


def convert_office_document(path: str, output_dir: str, progress=None) -> str:
    if progress is not None:
        progress("Starting LibreOffice", 0, 0)
    result = office_to_pdf(path, output_dir)
    if progress is not None:
        progress("Conversion complete", 1, 1)
    return result


def libreoffice_available() -> bool:
    return bool(shutil.which("soffice") or shutil.which("libreoffice"))


def soffice_version() -> str:
    for name in ("soffice", "libreoffice"):
        binary = shutil.which(name)
        if not binary:
            continue
        try:
            proc = subprocess.run(
                [binary, "--version"],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except Exception:
            continue
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().splitlines()[0]
    return ""


__all__ = [
    "compress_copy",
    "convert_office_document",
    "create_pdf_from_images",
    "decrypt_copy",
    "export_page_images",
    "export_text",
    "inspect_pdf_security",
    "libreoffice_available",
    "merge_pdfs",
    "ocr_pdf_copy",
    "protect_copy",
    "soffice_version",
    "split_copy",
    "tesseract_available",
]
