"""User-facing error types shared by the engine, services, and UI.

These live outside the PDF adapter so the UI can catch and explain failures
without importing a PDF library.
"""

from __future__ import annotations


class PdfError(Exception):
    """Base class for expected, user-facing PDF failures."""


class PdfPasswordRequired(PdfError):
    def __init__(self, message: str = "This document requires a password.", incorrect: bool = False):
        super().__init__(message)
        self.incorrect = incorrect


class PdfCorrupt(PdfError):
    pass


class PdfOperationError(PdfError):
    pass
