# Licensing notes

This is an engineering note, not legal advice. Review every dependency before a
commercial release.

## PyMuPDF / MuPDF

PyMuPDF is dual-licensed: AGPL-3.0 or a commercial licence from Artifex. If this
product is distributed as a closed-source commercial application, the AGPL path
is not suitable without complying with AGPL (which generally means releasing the
combined work's source). Options:

1. Buy a commercial PyMuPDF/MuPDF licence from Artifex.
2. Keep PyMuPDF for internal builds and replace the engine adapter with a
   permissively licensed engine such as PDFium (`pypdfium2`, Apache/BSD) plus
   `pypdf` (BSD) before distribution.
3. Ship this application under AGPL-3.0.

The UI does not import PyMuPDF directly. All engine usage is confined to
`src/pdf_studio/engines/`, so an engine swap is a contained project.

## Qt / PySide6

PySide6 is LGPL-3.0. Dynamic linking is standard; include the LGPL notices and
allow relinking as required. Some Qt modules have additional terms; audit the
final module list before release.

## Lucide icons

The icon SVGs in `src/pdf_studio/assets/icons/` are from Lucide
(https://lucide.dev), ISC licensed. The notice header is embedded in each SVG.

## OCR and Office export dependencies

- RapidOCR (`rapidocr_onnxruntime`) is Apache-2.0; ONNX Runtime is MIT.
  OpenCV headless, pulled in by the Word exporter, is Apache-2.0.
- `pdf2docx` is MIT in the tested 0.5.13 release. Its installed licence file
  names Artifex Software, Inc.; re-check the licence before distribution.
- `python-docx`, `openpyxl`, `python-pptx`, `fonttools`, and `termcolor` are
  MIT. `lxml` is BSD-3-Clause. `XlsxWriter` is BSD-2-Clause. `fire` is
  Apache-2.0.

The Office exporters run locally and do not send documents to a service. Their
output fidelity is approximate; see the README limitations.

## Tesseract / LibreOffice

Tesseract is Apache-2.0. LibreOffice is MPL-2.0/LGPL. They are optional,
separately installed tools; do not bundle them without reviewing their full
distribution terms and language data.

## Fonts

IBM Plex Sans is licensed under the SIL Open Font License. The app requests it
from the system and falls back to available UI fonts; it does not bundle font
files.
