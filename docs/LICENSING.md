# PDF Studio - Licensing Policy

- **Last updated:** 29 November 2026
- **Applies to:** PDF Studio 0.1.0 and later
- **Developer:** Sandeep Lohani
- **Contact:** osdev.admin@gmail.com

This policy explains the licence PDF Studio is released under, what every
redistributor has to do to stay compliant, and which third-party obligations
travel with the product.

## 1. The licence of PDF Studio itself

PDF Studio is **free software** published under the **GNU Affero General
Public License, version 3** (AGPL-3.0-only), copyright (c) 2026 Sandeep
Lohani. The full licence text is the `LICENSE` file at the root of the source
tree, the copyright notice is in `NOTICE`, and the plain-language summary is
in the **Terms of Use**.

The short version:

- You may run the application for any purpose, including commercially.
- You may study it, change it, and redistribute it, in source or binary form.
- You may charge whatever you like for the copies you distribute, and you may
  sell support or warranty.
- The only thing you owe is the licence itself and the source: keep the
  notices, mark your changes, and offer the Corresponding Source of what you
  distribute.

There is no fee, no account, no telemetry, and no lock-in.

## 2. Why the project is AGPL-3.0

PDF Studio links **PyMuPDF**, which is AGPL-3.0-only or Artifex commercially
licensed. That choice decides the licence of the whole application, because a
shipped build is a single combined work.

The three ways out were:

1. an Artifex commercial licence covers the release;
2. the whole application is released under AGPL-3.0, with its source published
   and offered alongside every binary;
3. PyMuPDF is removed from the shipped product and a permissively licensed
   engine is used instead.

**Route 2 was chosen.** It is the smallest change that is legally clean
without a purchase, and it fits a local-first developer tool that people are
encouraged to build on. Route 1 remains available to a commercial distributor
who wants to keep a build closed; route 3 remains the way to free the project
from copyleft later.

The practical consequence: **every published binary must point at the source
that produced it**, and the source is published in this repository.

## 3. What a redistributor has to do

AGPL-3.0 sections 4, 5 and 6 apply. In practice:

- ship the `LICENSE` file and the `NOTICE` file with every copy;
- keep every copyright, licence, attribution and no-warranty notice intact;
- state prominently that you modified the work, and give the date;
- convey the **machine-readable Corresponding Source** - the source needed to
  build, install, run and modify the work - under AGPL-3.0, either alongside
  the binary or from a designated place at no charge;
- keep clear directions next to the object code saying where the source is,
  and keep it available for as long as the object code is distributed;
- for a modified version that is made available to users over a network, offer
  those users the Corresponding Source of your modified version (section 13).

This project publishes a source tarball and a tagged GitHub release for every
binary it publishes, and every release note names the exact tag the binary was
built from. That is the "designated place at no charge" route of section 6(d).

## 4. The source offer in this project

- **Source repository:** the GitHub repository that ships this document.
- **Source tarball:** GitHub publishes `Source code (tar.gz)` and
  `Source code (zip)` automatically for every release tag.
- **Matching a binary to its source:** every release note names the tag, and
  the tag is the commit the binary was built from.
- **Build it yourself:** `docs/PACKAGING.md` documents how to reproduce every
  installer from that tag.

## 5. How third-party licences travel with the product

Every component listed in the Third-Party Notices keeps its own licence. The
application's own licence never overrides them, and no bundled component may
be redistributed in a way its licence forbids.

The general rule applied to each dependency:

- **Permissive licences** (Apache-2.0, MIT, BSD, ISC, zlib, PSF) - keep the
  licence text and the copyright notice, and for Apache-2.0 also keep the
  NOTICE file and state that the code was modified.
- **LGPL** (Qt) - keep the licence text, allow recipients to replace the
  shared libraries, and do not restrict reverse engineering for the purpose
  of debugging modifications.
- **AGPL or other strong copyleft** - the combined work inherits the
  obligations. PyMuPDF is the case that applies here, and it is satisfied
  because PDF Studio itself is AGPL-3.0.

The detailed inventory, with versions and per-component obligations, is in
`docs/THIRD_PARTY_INVENTORY.md`.

## 6. Qt and PySide6

PySide6-Essentials and shiboken6 are LGPL-3.0 (with GPL-2.0 and GPL-3.0 as
alternative grants). The obligations for a shipped build:

- ship the LGPL licence text and the Qt notices;
- keep Qt **dynamically linked**, so a recipient can replace the Qt libraries
  with their own modified build;
- do not prohibit reverse engineering of the Qt libraries for the purpose of
  debugging modifications to them - this is a condition of the LGPL grant, and
  it is not overridden by anything in PDF Studio's own licence;
- offer the Qt source, or a written offer to provide it, as LGPL-3.0
  section 6 requires;
- check any additional terms attached to individual Qt modules before
  release, and check whether the current build pulls in modules beyond
  Essentials.

## 7. Tesseract, Leptonica and language data

- **Tesseract OCR 5.5.1** - Apache-2.0. Apache-2.0 permits static linking,
  which is what the bundled build does. Ship the licence and NOTICE files, and
  state that the source was modified (the bundled binary is a local build).
- **Leptonica 1.83.1** - BSD-2-Clause. Keep the copyright notice and
  conditions in the source and binary distributions.
- **eng.traineddata** from `tessdata_fast` - Apache-2.0. Keep the notice.
- **libtiff** (TIFF Software Licence), **libjpeg-turbo** (IJG and BSD-3-Clause
  and zlib), **libpng** (libpng Licence), **zlib** (zlib Licence) - keep their
  notices.

The bundled Tesseract is a statically linked build produced by
`packaging/tesseract/build_tesseract.sh`; the same obligations apply as for
a dynamic build.

## 8. RapidOCR, ONNX Runtime and OpenCV

- **rapidocr-onnxruntime 1.4.4** - Apache-2.0, including the bundled ONNX
  model files. Ship the licence and NOTICE files.
- **onnxruntime 1.31.0** - MIT. Keep the notice.
- **opencv-python / opencv-python-headless 5.0.0.93** - Apache-2.0. Ship the
  licence and NOTICE files.

## 9. Office export and document libraries

`pdf2docx` (MIT), `python-docx` (MIT), `openpyxl` (MIT), `python-pptx` (MIT),
`XlsxWriter` (BSD-2-Clause), `lxml` (BSD-3-Clause), `numpy` (BSD-3-Clause
and others), `Pillow` (MIT-CMU), `pypdf` (BSD-3-Clause), `Shapely`
(BSD-3-Clause), `pyclipper` (MIT), `fonttools` (MIT), `termcolor` (MIT),
`protobuf` (BSD-3-Clause), `flatbuffers` (Apache-2.0), `networkx`
(BSD-3-Clause), `tqdm` (MPL-2.0 and MIT), `packaging` (Apache-2.0 or
BSD-2-Clause), `PyYAML` (MIT), `psutil` (BSD-3-Clause), `six` (MIT),
`typing_extensions` (PSF-2.0), `tabulate` (MIT).

All are permissive. Keep the notices. `tqdm` is dual-licensed MPL-2.0 and
MIT; the MIT option is used here, and the MPL file is included in the
installers so both notices travel with the build.

## 10. Fonts, icons and branding

- **Lucide icons** (ISC) - the notice header is embedded in each SVG file in
  `src/pdf_studio/assets/icons/`. Keep the headers.
- **IBM Plex Sans** (SIL Open Font Licence 1.1) - requested from the system,
  not bundled. If a font is ever bundled, the OFL requires the licence text
  and, for fonts with reserved font names, that those names are not used for
  modified versions.
- The PDF Studio name, logo and brand assets are the developer's own and are
  not covered by any third-party licence. The AGPL grants no trade mark
  rights (section 7(e)), so the name may not be used to imply endorsement.

## 11. Build and packaging tooling

**PyInstaller 6.22.3** is GPL-2.0-or-later with a special exception that
allows it to be used to build and distribute non-free, including commercial,
applications. The exception covers using PyInstaller itself; it grants
nothing about the libraries that are bundled. `altgraph` (MIT) and
`pyinstaller-hooks-contrib` (Apache-2.0 or GPL-2.0) are build-time only and
are not shipped.

## 12. Adding a dependency: the rule

Before a dependency is added:

1. record it in `src/pdf_studio/legal/inventory.py` and regenerate the
   inventory and notices;
2. read the licence in full, not just the label on the package index;
3. decide whether it is copyleft, source-available, or field-of-use
   restricted;
4. decide whether it is shipped or optional, and whether it is linked
   statically or dynamically;
5. confirm that copyleft, source-available, or restricted terms are compatible
   with the intended release;
6. confirm that the licence allows the intended use, including the static
   Tesseract build and the bundled model files.

## 13. Release checklist

Before any release, confirm each line:

- [x] The project is released under AGPL-3.0, and `LICENSE` and `NOTICE` are
      the AGPL-3.0 text and the copyright notice.
- [x] Every source file carries the AGPL-3.0 header.
- [x] The PyMuPDF question in section 2 is resolved: AGPL-3.0 applies to the
      combined work.
- [ ] Qt is dynamically linked and the LGPL notices and source offer ship.
- [ ] `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES` and the documents under
      `docs/` ship in the installer.
- [ ] `docs/THIRD_PARTY_INVENTORY.md` matches the versions actually built.
- [x] The public contact address `osdev.admin@gmail.com` is configured for support.
- [ ] The application version, the About dialog and the installer metadata
      agree.
- [ ] The trade marks of third parties are used only descriptively, and the
      non-affiliation statement still reads correctly.
- [ ] The release note names the tag the binary was built from, and the
      matching source tarball is published.

## 14. Questions

Developer: Sandeep Lohani
Contact: osdev.admin@gmail.com
