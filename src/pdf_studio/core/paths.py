"""Application data locations.

Set PDF_STUDIO_HOME to redirect all app state (useful for tests and portable
builds). Otherwise this follows the XDG base-directory convention on Linux and
falls back to a home-directory path on other platforms.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def app_home() -> Path:
    override = os.environ.get("PDF_STUDIO_HOME")
    if override:
        root = Path(override).expanduser()
    elif os.name == "nt":
        root = Path(os.environ.get("APPDATA", Path.home())) / "PDFStudio"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support" / "PDFStudio"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "pdf-studio"
    root.mkdir(parents=True, exist_ok=True)
    return root


def cache_dir() -> Path:
    override = os.environ.get("PDF_STUDIO_HOME")
    if override:
        root = Path(override).expanduser() / "cache"
    elif os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PDFStudio" / "cache"
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Caches" / "PDFStudio"
    else:
        root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "pdf-studio"
    root.mkdir(parents=True, exist_ok=True)
    return root


def log_dir() -> Path:
    path = app_home() / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path
