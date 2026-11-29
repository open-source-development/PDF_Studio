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

"""The third-party dependency inventory for PDF Studio.

Every component the application ships or depends on is listed here with the
version that was reviewed, the licence, and the obligation that licence
creates. ``scripts/render_legal_docs.py`` turns this into
``docs/THIRD_PARTY_INVENTORY.md`` and the root ``THIRD_PARTY_NOTICES`` file,
and ``tests/test_legal.py`` checks that the generated files are in date.

Update this file whenever a dependency is added, removed or upgraded, then
regenerate the documents.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Component", "INVENTORY", "REVIEWED_ON", "components"]

# The date the inventory below was last checked against the build environment.
REVIEWED_ON = "29 November 2026"


@dataclass(frozen=True)
class Component:
    """One third-party component and the obligation its licence creates."""

    name: str
    version: str
    license: str
    role: str
    project: str
    shipped: bool = True
    obligation: str = ""

    @property
    def status(self) -> str:
        return "shipped" if self.shipped else "not shipped"


def components() -> list[Component]:
    """Return every inventoried component."""

    return list(INVENTORY)


INVENTORY: tuple[Component, ...] = (
    # ------------------------------------------------------------------ engine
    Component(
        name="PyMuPDF",
        version="2.0 (MuPDF 1.28.5)",
        license="AGPL-3.0-only OR Artifex Commercial Licence",
        role="PDF parsing, rendering, editing and export engine",
        project="https://pymupdf.readthedocs.io/",
        obligation=(
            "Dual licensed. PDF Studio uses the AGPL-3.0 option, which is why "
            "PDF Studio itself is released under AGPL-3.0 and the source must "
            "be offered alongside every binary. See docs/LICENSING.md "
            "section 2."
        ),
    ),
    Component(
        name="MuPDF",
        version="1.28.5",
        license="AGPL-3.0-only OR Artifex Commercial Licence",
        role="PDF rendering core shipped inside PyMuPDF",
        project="https://mupdf.com/",
        obligation=(
            "Inherits the PyMuPDF dual licence. Covered by the same decision."
        ),
    ),
    Component(
        name="pypdf",
        version="6.21.2",
        license="BSD-3-Clause",
        role="Secondary PDF reading and page inspection",
        project="https://pypi.org/project/pypdf/",
        obligation="Keep the copyright notice and the licence text.",
    ),
    # --------------------------------------------------------------------- UI
    Component(
        name="PySide6-Essentials",
        version="6.10.3",
        license="LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only",
        role="Qt 6 user interface toolkit",
        project="https://www.qt.io/qt-for-python",
        obligation=(
            "Keep Qt dynamically linked, ship the LGPL text and notices, allow "
            "replacement of the libraries, allow reverse engineering for "
            "debugging modifications, and offer the Qt source. See "
            "docs/LICENSING.md section 6."
        ),
    ),
    Component(
        name="shiboken6",
        version="6.10.3",
        license="LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only",
        role="Python bindings generator used by PySide6",
        project="https://www.qt.io/qt-for-python",
        obligation="Same LGPL obligations as PySide6.",
    ),
    # -------------------------------------------------------------------- OCR
    Component(
        name="Tesseract OCR",
        version="5.5.1",
        license="Apache-2.0",
        role="Optional OCR engine, bundled as a static local build",
        project="https://github.com/tesseract-ocr/tesseract",
        obligation=(
            "Ship the licence and NOTICE files, and state that the source was "
            "modified. Apache-2.0 permits static linking."
        ),
    ),
    Component(
        name="Leptonica",
        version="1.83.1",
        license="BSD-2-Clause",
        role="Image processing library used by the bundled Tesseract",
        project="https://github.com/DanBloomberg/leptonica",
        obligation="Keep the copyright notice, conditions and disclaimer.",
    ),
    Component(
        name="eng.traineddata (tessdata_fast)",
        version="5.5.1 language data",
        license="Apache-2.0",
        role="English OCR model bundled with the Tesseract runtime",
        project="https://github.com/tesseract-ocr/tessdata_fast",
        obligation="Ship the licence and NOTICE files with the model data.",
    ),
    Component(
        name="libtiff",
        version="4.7.0",
        license="libtiff (TIFF Software Licence)",
        role="TIFF codec linked into the bundled Tesseract build",
        project="https://libtiff.gitlab.io/libtiff/",
        obligation="Keep the libtiff copyright notice and licence in the build.",
    ),
    Component(
        name="libjpeg-turbo",
        version="2.1.5",
        license="IJG AND BSD-3-Clause AND Zlib",
        role="JPEG codec linked into the bundled Tesseract build",
        project="https://libjpeg-turbo.org/",
        obligation="Keep the IJG and BSD notices in the build.",
    ),
    Component(
        name="libpng",
        version="1.6.43",
        license="libpng Licence (PNG Reference Library License)",
        role="PNG codec linked into the bundled Tesseract build",
        project="http://www.libpng.org/pub/png/libpng.html",
        obligation="Keep the libpng notice in the build.",
    ),
    Component(
        name="zlib",
        version="1.3",
        license="Zlib",
        role="Compression library linked into the bundled Tesseract build",
        project="https://zlib.net/",
        obligation="Keep the zlib notice in the build.",
    ),
    Component(
        name="pytesseract",
        version="0.3.13",
        license="Apache-2.0",
        role="Python wrapper that drives the Tesseract command",
        project="https://github.com/madmaze/pytesseract",
        obligation="Keep the licence and NOTICE files.",
    ),
    Component(
        name="rapidocr-onnxruntime",
        version="1.4.4",
        license="Apache-2.0",
        role="Zero-install OCR engine with bundled ONNX models",
        project="https://github.com/RapidAI/RapidOCR",
        obligation=(
            "Keep the licence and NOTICE files. The bundled model files are "
            "covered by the same licence."
        ),
    ),
    Component(
        name="onnxruntime",
        version="1.31.0",
        license="MIT",
        role="Inference runtime used by RapidOCR",
        project="https://onnxruntime.ai/",
        obligation="Keep the copyright notice and the licence text.",
    ),
    # ------------------------------------------------------------------ images
    Component(
        name="Pillow",
        version="13.0.0",
        license="MIT-CMU",
        role="Image handling for rendering, export and OCR frames",
        project="https://python-pillow.org/",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="opencv-python-headless",
        version="5.0.0.93",
        license="Apache-2.0",
        role="Image processing used by the PDF-to-Word converter",
        project="https://opencv.org/",
        obligation="Keep the licence and NOTICE files.",
    ),
    # ------------------------------------------------------------ office export
    Component(
        name="pdf2docx",
        version="0.5.13",
        license="MIT",
        role="PDF to Word conversion",
        project="https://github.com/dothinking/pdf2docx",
        obligation=(
            "Keep the copyright notice and the licence text. The installed "
            "licence file names Artifex Software, Inc.; re-check before "
            "distribution."
        ),
    ),
    Component(
        name="python-docx",
        version="1.2.0",
        license="MIT",
        role="Writing .docx files",
        project="https://github.com/python-openxml/python-docx",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="openpyxl",
        version="3.1.5",
        license="MIT",
        role="Writing .xlsx files",
        project="https://openpyxl.readthedocs.io/",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="XlsxWriter",
        version="3.3.0",
        license="BSD-2-Clause",
        role="Writing spreadsheet files",
        project="https://github.com/jmcnamara/XlsxWriter",
        obligation="Keep the copyright notice, conditions and disclaimer.",
    ),
    Component(
        name="python-pptx",
        version="1.0.2",
        license="MIT",
        role="Writing .pptx files",
        project="https://github.com/scanny/python-pptx",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="lxml",
        version="6.1.3",
        license="BSD-3-Clause",
        role="XML parsing for the Office export paths",
        project="https://lxml.de/",
        obligation="Keep the copyright notice, conditions and disclaimer.",
    ),
    Component(
        name="numpy",
        version="2.5.4",
        license="BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0",
        role="Array processing for the OCR and export paths",
        project="https://numpy.org/",
        obligation="Keep the notices of the bundled licences.",
    ),
    Component(
        name="Shapely",
        version="2.2.0",
        license="BSD-3-Clause",
        role="Geometry helpers used by the conversion pipeline",
        project="https://shapely.readthedocs.io/",
        obligation="Keep the copyright notice, conditions and disclaimer.",
    ),
    Component(
        name="pyclipper",
        version="1.4.0",
        license="MIT",
        role="Polygon clipping used by the conversion pipeline",
        project="https://github.com/SpatialAnalysis/pyclipper",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="fonttools",
        version="4.68.0",
        license="MIT",
        role="Font inspection and repair",
        project="https://github.com/fonttools/fonttools",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="termcolor",
        version="3.3.0",
        license="MIT",
        role="Coloured console output",
        project="https://github.com/termstandard/termcolor",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="protobuf",
        version="7.36.2",
        license="BSD-3-Clause",
        role="Serialisation used by the ONNX models",
        project="https://protobuf.dev/",
        obligation="Keep the copyright notice, conditions and disclaimer.",
    ),
    Component(
        name="flatbuffers",
        version="25.12.19",
        license="Apache-2.0",
        role="Serialisation used by the ONNX models",
        project="https://github.com/google/flatbuffers",
        obligation="Keep the licence and NOTICE files.",
    ),
    Component(
        name="networkx",
        version="3.7",
        license="BSD-3-Clause",
        role="Graph algorithms used by the conversion pipeline",
        project="https://networkx.org/",
        obligation="Keep the copyright notice, conditions and disclaimer.",
    ),
    Component(
        name="tqdm",
        version="4.70.1",
        license="MPL-2.0 AND MIT",
        role="Progress reporting during long conversions",
        project="https://tqdm.github.io/",
        obligation=(
            "Dual licensed. The MIT option is used. Ship both licence files so "
            "the MPL notice travels with the build."
        ),
    ),
    Component(
        name="packaging",
        version="26.3",
        license="Apache-2.0 OR BSD-2-Clause",
        role="Version and metadata handling",
        project="https://github.com/pypa/packaging",
        obligation="Keep the notice of the chosen licence.",
    ),
    Component(
        name="PyYAML",
        version="6.0.3",
        license="MIT",
        role="YAML parsing used by a dependency",
        project="https://pyyaml.org/",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="psutil",
        version="7.2.2",
        license="BSD-3-Clause",
        role="Process and system information",
        project="https://github.com/giampaolo/psutil",
        obligation="Keep the copyright notice, conditions and disclaimer.",
    ),
    Component(
        name="six",
        version="1.17.0",
        license="MIT",
        role="Python 2 and 3 compatibility helpers",
        project="https://github.com/benjaminp/six",
        obligation="Keep the copyright notice and the licence text.",
    ),
    Component(
        name="typing_extensions",
        version="4.16.0",
        license="PSF-2.0",
        role="Typing backports",
        project="https://github.com/python/typing_extensions",
        obligation="Keep the PSF licence notice.",
    ),
    Component(
        name="tabulate",
        version="0.10.0",
        license="MIT",
        role="Table formatting in command-line output",
        project="https://github.com/astanin/python-tabulate",
        obligation="Keep the copyright notice and the licence text.",
    ),
    # ------------------------------------------------------------------ assets
    Component(
        name="Lucide icons",
        version="bundled SVG set",
        license="ISC",
        role="User-interface icon artwork",
        project="https://lucide.dev/",
        obligation=(
            "The notice header is embedded in each SVG file. Keep the headers "
            "when the icons are copied or modified."
        ),
    ),
    Component(
        name="IBM Plex Sans",
        version="system font, not bundled",
        license="SIL Open Font Licence 1.1",
        role="Preferred interface font when the system provides it",
        project="https://github.com/IBM/plex",
        shipped=False,
        obligation=(
            "Not redistributed. If a font is ever bundled, the OFL requires the "
            "licence text and the reserved font name rules to be respected."
        ),
    ),
    # ------------------------------------------------------------- build tools
    Component(
        name="PyInstaller",
        version="6.22.3",
        license="GPL-2.0-or-later with a special exception",
        role="Build-time packaging of the application",
        project="https://pyinstaller.org/",
        shipped=False,
        obligation=(
            "The special exception allows PyInstaller to be used to build and "
            "distribute proprietary applications. It grants nothing about the "
            "bundled libraries."
        ),
    ),
    Component(
        name="pyinstaller-hooks-contrib",
        version="2026.9",
        license="Apache-2.0 OR GPL-2.0",
        role="Build-time hooks for PyInstaller",
        project="https://github.com/pyinstaller/pyinstaller-hooks-contrib",
        shipped=False,
        obligation="Build-time only; not shipped with the application.",
    ),
    Component(
        name="altgraph",
        version="0.17.5",
        license="MIT",
        role="Build-time dependency graph used by PyInstaller",
        project="https://github.com/ronaldoussoren/altgraph",
        shipped=False,
        obligation="Build-time only; not shipped with the application.",
    ),
    # ------------------------------------------------- present but not imported
    Component(
        name="pymupdf4llm",
        version="2.0",
        license="AGPL-3.0-only OR Artifex Commercial Licence",
        role="Not imported by PDF Studio; present in the development environment",
        project="https://github.com/pymupdf/pymupdf4llm",
        shipped=False,
        obligation=(
            "Not used and not shipped. It shares the PyMuPDF dual licence, so "
            "it must not be added to a distributed build without the rule in "
            "section 12 of the licensing policy being applied."
        ),
    ),
    Component(
        name="pymupdf_layout",
        version="2.0",
        license="AGPL-3.0-only OR Artifex Commercial Licence",
        role="Not imported by PDF Studio; present in the development environment",
        project="https://github.com/pymupdf/pymupdf",
        shipped=False,
        obligation=(
            "Not used and not shipped. It shares the PyMuPDF dual licence."
        ),
    ),
)
