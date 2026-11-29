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
