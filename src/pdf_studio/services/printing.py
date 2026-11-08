"""Printing through the platform print dialog.

Pages are rendered as images for the print job. This keeps printing independent
of any viewer-side caching and works with the PDF content as it currently exists
in memory, including unsaved edits.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import QApplication

from pdf_studio.core.document import DocumentSession
from pdf_studio.core.errors import PdfOperationError


def print_document(session: DocumentSession, parent=None) -> bool:
    printer = QPrinter(QPrinter.HighResolution)
    printer.setDocName(session.display_name)
    dialog = QPrintDialog(printer, parent)
    dialog.setWindowTitle(f"Print {session.display_name}")
    if dialog.exec() != QPrintDialog.Accepted:
        return False

    painter = QPainter()
    if not painter.begin(printer):
        raise PdfOperationError("The print job could not be started. Check the selected printer.")

    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        page_rect = printer.pageRect(QPrinter.DevicePixel)
        if page_rect.isEmpty():
            raise PdfOperationError("The selected printer reported an empty page area.")
        for page in range(session.page_count):
            if page > 0:
                printer.newPage()
            rendered = session.engine.render_page(page, zoom=2.0, annots=True)
            image = QImage(
                rendered.samples,
                rendered.width,
                rendered.height,
                rendered.stride,
                QImage.Format.Format_RGB888,
            ).copy()
            scaled = image.size().scaled(
                page_rect.size().toSize(), Qt.KeepAspectRatio
            )
            target_w = scaled.width()
            target_h = scaled.height()
            x = page_rect.x() + (page_rect.width() - target_w) / 2
            y = page_rect.y() + (page_rect.height() - target_h) / 2
            painter.drawImage(
                int(x),
                int(y),
                int(target_w),
                int(target_h),
                image,
                0,
                0,
                image.width(),
                image.height(),
            )
    finally:
        painter.end()
        QApplication.restoreOverrideCursor()
    return True
