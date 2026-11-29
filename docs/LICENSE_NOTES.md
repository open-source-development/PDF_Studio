# Licensing notes

This is an engineering note, not legal advice. The canonical policy is
`docs/LICENSING.md`, which is generated from `src/pdf_studio/legal/texts.py`;
the generated documents and the shipped installers always agree.

## Decision

PDF Studio is released under **AGPL-3.0-only**. PyMuPDF is dual-licensed
(AGPL-3.0 or an Artifex commercial licence) and is linked into the shipped
application, so the AGPL option was chosen and the whole application was put
under the same licence. The source is published alongside every binary.

Two ways out remain open for the future:

1. Buy a commercial PyMuPDF/MuPDF licence from Artifex, which would allow a
   differently licensed distribution.
2. Replace the engine adapter with a permissively licensed engine such as
   PDFium (`pypdfium2`, Apache-2.0/BSD-3-Clause) plus `pypdf`
   (BSD-3-Clause), and release under a permissive licence.

The UI does not import PyMuPDF directly. All engine usage is confined to
`src/pdf_studio/engines/`, so an engine swap is a contained project.

## What ships with every binary

- `LICENSE` — the verbatim GNU AGPL-3.0 text.
- `NOTICE` — the copyright notice and the Corresponding Source offer that
  AGPL-3.0 section 6 requires.
- `THIRD_PARTY_NOTICES` — the notices for every bundled component.
- `docs/TERMS.md`, `docs/PRIVACY.md`, `docs/LICENSING.md` and
  `docs/THIRD_PARTY_INVENTORY.md` — the policy documents.

`packaging/verify_bundle.py` fails the build when the legal documents are
missing from a bundle, and `packaging/linux/test_minimal_container.sh` checks
the same for the Debian package.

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

Tesseract is Apache-2.0 and is bundled as a statically linked build, which
Apache-2.0 permits. LibreOffice is MPL-2.0/LGPL and stays optional and
separately installed; do not bundle it without reviewing its full distribution
terms and language data.

## Fonts

IBM Plex Sans is licensed under the SIL Open Font License. The app requests it
from the system and falls back to available UI fonts; it does not bundle font
files.

## Packaging tools

PyInstaller is GPL-2.0-or-later with the usual exception that allows it to
bundle and distribute any application. The exception covers PyInstaller
itself; it grants nothing about the libraries that are bundled with it.
