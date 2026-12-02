# PDF Studio - Third-Party Inventory

- **Last reviewed:** 29 November 2026
- **Applies to:** PDF Studio 0.1.1 and later
- **Developer:** Sandeep Lohani

Every third-party component the application ships or depends on, with the version that was reviewed, the licence, and the obligation that licence creates. This file is generated from `src/pdf_studio/legal/inventory.py`; edit that file and run `python scripts/render_legal_docs.py`.

## Summary

- **Components inventoried:** 45
- **Shipped with the application:** 39
- **Build-time or development only:** 6

The one component that decided how the application may be released is **PyMuPDF**, which is AGPL-3.0 or Artifex Commercial dual licensed. PDF Studio uses the AGPL-3.0 option and is therefore itself released under AGPL-3.0. See `docs/LICENSING.md` section 2.

## Shipped with the application

### PyMuPDF

- **Version reviewed:** 2.0 (MuPDF 1.28.5)
- **Licence:** AGPL-3.0-only OR Artifex Commercial Licence
- **Role:** PDF parsing, rendering, editing and export engine
- **Project:** https://pymupdf.readthedocs.io/
- **Status:** shipped
- **Obligation:** Dual licensed. PDF Studio uses the AGPL-3.0 option, which is why PDF Studio itself is released under AGPL-3.0 and the source must be offered alongside every binary. See docs/LICENSING.md section 2.

### MuPDF

- **Version reviewed:** 1.28.5
- **Licence:** AGPL-3.0-only OR Artifex Commercial Licence
- **Role:** PDF rendering core shipped inside PyMuPDF
- **Project:** https://mupdf.com/
- **Status:** shipped
- **Obligation:** Inherits the PyMuPDF dual licence. Covered by the same decision.

### pypdf

- **Version reviewed:** 6.21.2
- **Licence:** BSD-3-Clause
- **Role:** Secondary PDF reading and page inspection
- **Project:** https://pypi.org/project/pypdf/
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### PySide6-Essentials

- **Version reviewed:** 6.10.3
- **Licence:** LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only
- **Role:** Qt 6 user interface toolkit
- **Project:** https://www.qt.io/qt-for-python
- **Status:** shipped
- **Obligation:** Keep Qt dynamically linked, ship the LGPL text and notices, allow replacement of the libraries, allow reverse engineering for debugging modifications, and offer the Qt source. See docs/LICENSING.md section 6.

### shiboken6

- **Version reviewed:** 6.10.3
- **Licence:** LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only
- **Role:** Python bindings generator used by PySide6
- **Project:** https://www.qt.io/qt-for-python
- **Status:** shipped
- **Obligation:** Same LGPL obligations as PySide6.

### Tesseract OCR

- **Version reviewed:** 5.5.1
- **Licence:** Apache-2.0
- **Role:** Optional OCR engine, bundled as a static local build
- **Project:** https://github.com/tesseract-ocr/tesseract
- **Status:** shipped
- **Obligation:** Ship the licence and NOTICE files, and state that the source was modified. Apache-2.0 permits static linking.

### Leptonica

- **Version reviewed:** 1.83.1
- **Licence:** BSD-2-Clause
- **Role:** Image processing library used by the bundled Tesseract
- **Project:** https://github.com/DanBloomberg/leptonica
- **Status:** shipped
- **Obligation:** Keep the copyright notice, conditions and disclaimer.

### eng.traineddata (tessdata_fast)

- **Version reviewed:** 5.5.1 language data
- **Licence:** Apache-2.0
- **Role:** English OCR model bundled with the Tesseract runtime
- **Project:** https://github.com/tesseract-ocr/tessdata_fast
- **Status:** shipped
- **Obligation:** Ship the licence and NOTICE files with the model data.

### libtiff

- **Version reviewed:** 4.7.0
- **Licence:** libtiff (TIFF Software Licence)
- **Role:** TIFF codec linked into the bundled Tesseract build
- **Project:** https://libtiff.gitlab.io/libtiff/
- **Status:** shipped
- **Obligation:** Keep the libtiff copyright notice and licence in the build.

### libjpeg-turbo

- **Version reviewed:** 2.1.5
- **Licence:** IJG AND BSD-3-Clause AND Zlib
- **Role:** JPEG codec linked into the bundled Tesseract build
- **Project:** https://libjpeg-turbo.org/
- **Status:** shipped
- **Obligation:** Keep the IJG and BSD notices in the build.

### libpng

- **Version reviewed:** 1.6.43
- **Licence:** libpng Licence (PNG Reference Library License)
- **Role:** PNG codec linked into the bundled Tesseract build
- **Project:** http://www.libpng.org/pub/png/libpng.html
- **Status:** shipped
- **Obligation:** Keep the libpng notice in the build.

### zlib

- **Version reviewed:** 1.3
- **Licence:** Zlib
- **Role:** Compression library linked into the bundled Tesseract build
- **Project:** https://zlib.net/
- **Status:** shipped
- **Obligation:** Keep the zlib notice in the build.

### pytesseract

- **Version reviewed:** 0.3.13
- **Licence:** Apache-2.0
- **Role:** Python wrapper that drives the Tesseract command
- **Project:** https://github.com/madmaze/pytesseract
- **Status:** shipped
- **Obligation:** Keep the licence and NOTICE files.

### rapidocr-onnxruntime

- **Version reviewed:** 1.4.4
- **Licence:** Apache-2.0
- **Role:** Zero-install OCR engine with bundled ONNX models
- **Project:** https://github.com/RapidAI/RapidOCR
- **Status:** shipped
- **Obligation:** Keep the licence and NOTICE files. The bundled model files are covered by the same licence.

### onnxruntime

- **Version reviewed:** 1.31.0
- **Licence:** MIT
- **Role:** Inference runtime used by RapidOCR
- **Project:** https://onnxruntime.ai/
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### Pillow

- **Version reviewed:** 13.0.0
- **Licence:** MIT-CMU
- **Role:** Image handling for rendering, export and OCR frames
- **Project:** https://python-pillow.org/
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### opencv-python-headless

- **Version reviewed:** 5.0.0.93
- **Licence:** Apache-2.0
- **Role:** Image processing used by the PDF-to-Word converter
- **Project:** https://opencv.org/
- **Status:** shipped
- **Obligation:** Keep the licence and NOTICE files.

### pdf2docx

- **Version reviewed:** 0.5.13
- **Licence:** MIT
- **Role:** PDF to Word conversion
- **Project:** https://github.com/dothinking/pdf2docx
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text. The installed licence file names Artifex Software, Inc.; re-check before distribution.

### python-docx

- **Version reviewed:** 1.2.0
- **Licence:** MIT
- **Role:** Writing .docx files
- **Project:** https://github.com/python-openxml/python-docx
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### openpyxl

- **Version reviewed:** 3.1.5
- **Licence:** MIT
- **Role:** Writing .xlsx files
- **Project:** https://openpyxl.readthedocs.io/
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### XlsxWriter

- **Version reviewed:** 3.3.0
- **Licence:** BSD-2-Clause
- **Role:** Writing spreadsheet files
- **Project:** https://github.com/jmcnamara/XlsxWriter
- **Status:** shipped
- **Obligation:** Keep the copyright notice, conditions and disclaimer.

### python-pptx

- **Version reviewed:** 1.0.2
- **Licence:** MIT
- **Role:** Writing .pptx files
- **Project:** https://github.com/scanny/python-pptx
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### lxml

- **Version reviewed:** 6.1.3
- **Licence:** BSD-3-Clause
- **Role:** XML parsing for the Office export paths
- **Project:** https://lxml.de/
- **Status:** shipped
- **Obligation:** Keep the copyright notice, conditions and disclaimer.

### numpy

- **Version reviewed:** 2.5.4
- **Licence:** BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0
- **Role:** Array processing for the OCR and export paths
- **Project:** https://numpy.org/
- **Status:** shipped
- **Obligation:** Keep the notices of the bundled licences.

### Shapely

- **Version reviewed:** 2.2.0
- **Licence:** BSD-3-Clause
- **Role:** Geometry helpers used by the conversion pipeline
- **Project:** https://shapely.readthedocs.io/
- **Status:** shipped
- **Obligation:** Keep the copyright notice, conditions and disclaimer.

### pyclipper

- **Version reviewed:** 1.4.0
- **Licence:** MIT
- **Role:** Polygon clipping used by the conversion pipeline
- **Project:** https://github.com/SpatialAnalysis/pyclipper
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### fonttools

- **Version reviewed:** 4.68.0
- **Licence:** MIT
- **Role:** Font inspection and repair
- **Project:** https://github.com/fonttools/fonttools
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### termcolor

- **Version reviewed:** 3.3.0
- **Licence:** MIT
- **Role:** Coloured console output
- **Project:** https://github.com/termstandard/termcolor
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### protobuf

- **Version reviewed:** 7.36.2
- **Licence:** BSD-3-Clause
- **Role:** Serialisation used by the ONNX models
- **Project:** https://protobuf.dev/
- **Status:** shipped
- **Obligation:** Keep the copyright notice, conditions and disclaimer.

### flatbuffers

- **Version reviewed:** 25.12.19
- **Licence:** Apache-2.0
- **Role:** Serialisation used by the ONNX models
- **Project:** https://github.com/google/flatbuffers
- **Status:** shipped
- **Obligation:** Keep the licence and NOTICE files.

### networkx

- **Version reviewed:** 3.7
- **Licence:** BSD-3-Clause
- **Role:** Graph algorithms used by the conversion pipeline
- **Project:** https://networkx.org/
- **Status:** shipped
- **Obligation:** Keep the copyright notice, conditions and disclaimer.

### tqdm

- **Version reviewed:** 4.70.1
- **Licence:** MPL-2.0 AND MIT
- **Role:** Progress reporting during long conversions
- **Project:** https://tqdm.github.io/
- **Status:** shipped
- **Obligation:** Dual licensed. The MIT option is used. Ship both licence files so the MPL notice travels with the build.

### packaging

- **Version reviewed:** 26.3
- **Licence:** Apache-2.0 OR BSD-2-Clause
- **Role:** Version and metadata handling
- **Project:** https://github.com/pypa/packaging
- **Status:** shipped
- **Obligation:** Keep the notice of the chosen licence.

### PyYAML

- **Version reviewed:** 6.0.3
- **Licence:** MIT
- **Role:** YAML parsing used by a dependency
- **Project:** https://pyyaml.org/
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### psutil

- **Version reviewed:** 7.2.2
- **Licence:** BSD-3-Clause
- **Role:** Process and system information
- **Project:** https://github.com/giampaolo/psutil
- **Status:** shipped
- **Obligation:** Keep the copyright notice, conditions and disclaimer.

### six

- **Version reviewed:** 1.17.0
- **Licence:** MIT
- **Role:** Python 2 and 3 compatibility helpers
- **Project:** https://github.com/benjaminp/six
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### typing_extensions

- **Version reviewed:** 4.16.0
- **Licence:** PSF-2.0
- **Role:** Typing backports
- **Project:** https://github.com/python/typing_extensions
- **Status:** shipped
- **Obligation:** Keep the PSF licence notice.

### tabulate

- **Version reviewed:** 0.10.0
- **Licence:** MIT
- **Role:** Table formatting in command-line output
- **Project:** https://github.com/astanin/python-tabulate
- **Status:** shipped
- **Obligation:** Keep the copyright notice and the licence text.

### Lucide icons

- **Version reviewed:** bundled SVG set
- **Licence:** ISC
- **Role:** User-interface icon artwork
- **Project:** https://lucide.dev/
- **Status:** shipped
- **Obligation:** The notice header is embedded in each SVG file. Keep the headers when the icons are copied or modified.

## Build-time or development only

### IBM Plex Sans

- **Version reviewed:** system font, not bundled
- **Licence:** SIL Open Font Licence 1.1
- **Role:** Preferred interface font when the system provides it
- **Project:** https://github.com/IBM/plex
- **Status:** not shipped
- **Obligation:** Not redistributed. If a font is ever bundled, the OFL requires the licence text and the reserved font name rules to be respected.

### PyInstaller

- **Version reviewed:** 6.22.3
- **Licence:** GPL-2.0-or-later with a special exception
- **Role:** Build-time packaging of the application
- **Project:** https://pyinstaller.org/
- **Status:** not shipped
- **Obligation:** The special exception allows PyInstaller to be used to build and distribute proprietary applications. It grants nothing about the bundled libraries.

### pyinstaller-hooks-contrib

- **Version reviewed:** 2026.9
- **Licence:** Apache-2.0 OR GPL-2.0
- **Role:** Build-time hooks for PyInstaller
- **Project:** https://github.com/pyinstaller/pyinstaller-hooks-contrib
- **Status:** not shipped
- **Obligation:** Build-time only; not shipped with the application.

### altgraph

- **Version reviewed:** 0.17.5
- **Licence:** MIT
- **Role:** Build-time dependency graph used by PyInstaller
- **Project:** https://github.com/ronaldoussoren/altgraph
- **Status:** not shipped
- **Obligation:** Build-time only; not shipped with the application.

### pymupdf4llm

- **Version reviewed:** 2.0
- **Licence:** AGPL-3.0-only OR Artifex Commercial Licence
- **Role:** Not imported by PDF Studio; present in the development environment
- **Project:** https://github.com/pymupdf/pymupdf4llm
- **Status:** not shipped
- **Obligation:** Not used and not shipped. It shares the PyMuPDF dual licence, so it must not be added to a distributed build without the rule in section 12 of the licensing policy being applied.

### pymupdf_layout

- **Version reviewed:** 2.0
- **Licence:** AGPL-3.0-only OR Artifex Commercial Licence
- **Role:** Not imported by PDF Studio; present in the development environment
- **Project:** https://github.com/pymupdf/pymupdf
- **Status:** not shipped
- **Obligation:** Not used and not shipped. It shares the PyMuPDF dual licence.

## Adding a dependency

Before a dependency is added, read `docs/LICENSING.md` section 12: record it in `src/pdf_studio/legal/inventory.py`, read the licence in full, decide whether it is copyleft, decide whether it is shipped or optional and linked statically or dynamically, and confirm that copyleft or restricted terms are compatible with the release. Then regenerate this file and the notices.
