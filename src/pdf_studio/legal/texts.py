"""Canonical legal wording for PDF Studio.

This module is the single source of truth for the documents the application
shows under **Help -> Legal & licences** and for the Markdown files under
``docs/``. Keep the text plain so it renders in the Qt Markdown engine without
tables or exotic syntax.

``scripts/render_legal_docs.py`` regenerates the repository copies;
``tests/test_legal.py`` fails when they drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass

from pdf_studio import SUPPORT_EMAIL, __version__

__all__ = [
    "CONTACT_EMAIL",
    "DOCUMENT_TITLES",
    "LegalDocument",
    "LICENSING",
    "PRIVACY",
    "TERMS",
    "THIRD_PARTY_NOTICES",
    "documents",
]

# Public support address used by the application, generated legal documents,
# source distribution and installer metadata.
CONTACT_EMAIL = SUPPORT_EMAIL

@dataclass(frozen=True)
class LegalDocument:
    """One legal document that the application can display."""

    key: str
    title: str
    body: str

    @property
    def filename(self) -> str:
        return f"{self.key}.md"


TERMS = f"""# PDF Studio - Terms of Use

- **Last updated:** 29 November 2026
- **Applies to:** PDF Studio {__version__} and later
- **Developer:** Sandeep Lohani
- **Contact:** {CONTACT_EMAIL}
- **Licence:** GNU Affero General Public License, version 3 (AGPL-3.0-only)

## 1. Who these terms are for

These terms apply to anyone who installs, copies, runs, modifies or
redistributes PDF Studio (the "application"). If you use the application on
behalf of a company or organisation, you confirm that you have authority to
bind that organisation.

## 2. Licence

PDF Studio is free software published under the **GNU Affero General Public
License, version 3** (AGPL-3.0-only). The full licence text is the `LICENSE`
file at the root of the source tree, and it ships with every build.

That licence grants you, irrevocably and free of charge:

- the right to run the unmodified application for any purpose;
- the right to study how it works and to change it;
- the right to redistribute copies;
- the right to distribute modified versions, provided you meet the conditions
  in section 4.

There is no fee and no account. Section 4 applies only when you give a copy
to somebody else.

## 3. Your documents

The application processes PDF files on your own device. You keep every right in
your documents. The developer claims no rights over your documents, and - as
described in the Privacy Notice - the application does not upload them
anywhere.

You are responsible for having the right to open, process, store and share the
documents you handle, and for complying with any data-protection law that
applies to them.

## 4. Conditions on redistribution

If you redistribute the application, or a modified version of it, AGPL-3.0
requires you to:

1. **Pass on the licence.** Every copy must carry the same licence, and you
   must give every recipient a copy of the AGPL-3.0 text.
2. **Keep the notices.** Copyright, licence and attribution notices must stay
   intact, and any notice of the absence of a warranty must stay intact.
3. **Mark your changes.** Say prominently that you modified the work, and give
   the date of the change.
4. **Offer the source.** You must convey the machine-readable **Corresponding
   Source** of the work - the source needed to build, install, run and modify
   it - under the same licence, in one of the ways section 6 of the AGPL
   allows: alongside the binary, from a designated place at no charge, or, for
   an occasional non-commercial copy, with a written offer.
5. **Say where the source is.** Keep clear directions next to the object code
   saying where the Corresponding Source can be obtained, and keep it
   available for as long as you distribute the object code.

You may charge for the copies you distribute, and you may sell support or
warranty. You may not impose any further restriction on the rights the AGPL
grants, including a fee for exercising them.

## 5. Remote network interaction

AGPL-3.0 section 13 requires that, if you modify the application and make it
available to users who interact with it remotely over a network, those users
must be able to receive the Corresponding Source of your modified version, at
no charge, through a standard means of copying software.

PDF Studio is a desktop application and makes no network requests, so this
condition does not arise in the application as published. It applies to a
modified version that adds a server or a hosted service.

## 6. Your own additions

You may contribute improvements. Contributions are accepted under the same
AGPL-3.0 licence, unless you explicitly say otherwise in writing.

## 7. No warranty

The application is provided **"as is"**, without warranty of any kind, express
or implied, including the warranties of merchantability, fitness for a
particular purpose, accuracy of OCR output, and non-infringement. This is
AGPL-3.0 section 15.

OCR output can be wrong. Always check recognised text against the original
document. The application is a preview build: it may contain defects, and it
may lose unsaved work.

## 8. Limitation of liability

To the maximum extent permitted by law, the developer is not liable for any
indirect, incidental, special, consequential or punitive damages, or for any
loss of data, lost profits, lost revenue, lost business, or business
interruption, arising out of your use of the application. This is AGPL-3.0
section 16.

## 9. Trade marks

The application, its name, logo, interface design and documentation are owned
by the developer and are protected by copyright, trade mark and other laws.
"PDF Studio" is a trade mark of the developer. The AGPL grants no trade mark
rights, and says so explicitly in its section 7(e).

Third-party names, including Adobe, Acrobat, ABBYY, FineReader, Tesseract, Qt
and PyMuPDF, are the property of their respective owners and are used only to
identify compatibility, provenance or comparison. PDF Studio is not affiliated
with, endorsed by, or sponsored by any of them.

## 10. OCR and third-party runtimes

The application can run optical character recognition locally using RapidOCR or
Tesseract. Both run on your device. Recognised text is derived from your own
documents and remains subject to section 3.

Third-party components keep their own licences. See the Licensing Policy and
the Third-Party Notices for the full list and the obligations they carry.

## 11. Feedback

If you send suggestions, bug reports or other feedback, you give the developer
a perpetual, worldwide, irrevocable, royalty-free licence to use it without
restriction or payment, and you confirm that you have the right to send it.
Do not send confidential or personal information in feedback.

## 12. Changes to these terms

The developer may update these terms. The version shipped with each release
controls for that release. Material changes will be noted in the release
notes. A change to these terms never removes a licence you already hold for a
version you received under AGPL-3.0.

## 13. No service level

The application is provided without any service level. No uptime guarantee,
support response time, or compatibility guarantee is given.

## 14. Governing law

These terms are governed by the laws of the jurisdiction in which the
developer resides, without regard to conflict-of-law rules and excluding the
United Nations Convention on Contracts for the International Sale of Goods. If
you are a consumer, the mandatory consumer protections of your country of
residence still apply.

## 15. Contact

Developer: Sandeep Lohani
Contact: {CONTACT_EMAIL}
"""


PRIVACY = f"""# PDF Studio - Privacy Notice

- **Last updated:** 29 November 2026
- **Applies to:** PDF Studio {__version__} and later
- **Developer:** Sandeep Lohani
- **Contact:** {CONTACT_EMAIL}

## 1. The short version

PDF Studio is local-first. It has no account system, no analytics, no
advertising, no tracking and no telemetry. The application does not send your
documents, your OCR results or your personal data to the developer or to
anyone else. OCR runs on your own device.

## 2. Who is responsible

The developer is responsible for the processing described here.
Developer: Sandeep Lohani. Contact: {CONTACT_EMAIL}.

## 3. What stays on your device

PDF Studio reads and writes only on the device it runs on. The following data
is stored locally, under your user account:

- **The files you open.** Documents are read in place. They are not uploaded,
  and they are not copied into the application's own storage, except for the
  optional backup and recovery files described below.
- **Settings** (`settings.ini`): interface preferences, the selected OCR
  engine, the window layout, and similar configuration.
- **Recent-file library** (`library.db`, a SQLite database): the full path,
  file name, open time, page count and pinned flag for the files you opened.
  It never stores document contents.
- **Logs** (`logs/`): technical events and error messages. Log entries can
  contain file paths and short excerpts of error text.
- **Cache** (`cache/`): rendered page thumbnails and temporary render output.
- **Recovery data** (`recovery/`): autosaved session state, written when
  recovery is enabled, so an interrupted edit can be resumed.
- **Backups**: if you keep backups enabled, a copy of a saved file may be
  written beside the original.

## 4. Where those files live

- **Windows:** `%APPDATA%\\PDFStudio` for settings, library and logs;
  `%LOCALAPPDATA%\\PDFStudio\\cache` for the cache.
- **macOS:** `~/Library/Application Support/PDFStudio` for settings, library
  and logs; `~/Library/Caches/PDFStudio` for the cache.
- **Linux:** `$XDG_DATA_HOME/pdf-studio` (by default
  `~/.local/share/pdf-studio`) for settings, library and logs;
  `$XDG_CACHE_HOME/pdf-studio` (by default `~/.cache/pdf-studio`) for the
  cache.
- **All platforms:** setting the `PDF_STUDIO_HOME` environment variable
  redirects all of the above to a directory you choose, which is useful for a
  portable installation.

## 5. What is never collected

- No document contents, extracted text, OCR output, document metadata or
  thumbnails are transmitted anywhere.
- No usage analytics, crash telemetry, error reporting or device
  fingerprinting.
- No advertising, no profiling, and no third-party tracking.
- No cookies: the application does not use a browser, a web view, or an
  advertising identifier.

## 6. OCR

Both OCR engines run locally.

- **RapidOCR** runs inside the application through ONNX Runtime. Its models
  are bundled with the application.
- **Tesseract** is a separate local program with its language data on the
  same device.

No network connection is needed for OCR, and no cloud OCR service is used or
offered. Recognised text is written back into the document you are editing on
your own device.

## 7. Network access

The application's own code does not make network requests. There is no
automatic update check, no crash upload, and no phone-home behaviour.

If you use an operating-system feature that requires the internet - for
example opening a link in your browser, or installing an optional dependency
such as LibreOffice - that traffic is handled by the operating system or by
the installer and is outside the scope of this notice.

## 8. Third-party components

The application bundles third-party components, all of which run locally and
none of which collect or transmit data. Their licences are listed in the
Third-Party Notices. In summary: PyMuPDF and MuPDF (AGPL-3.0), Qt through
PySide6 and shiboken6 (LGPL-3.0), Tesseract and Leptonica (Apache-2.0 and
BSD-2-Clause), RapidOCR (Apache-2.0), ONNX Runtime (MIT), OpenCV (Apache-2.0),
Pillow (MIT-CMU), and the Office export libraries (MIT and BSD).

PDF Studio itself is published under the GNU Affero General Public License,
version 3. That licence requires the source code to be published and offered
alongside every binary; it imposes no condition on the documents you open.

## 9. Optional external programs

PDF Studio can hand a document to LibreOffice for conversion if LibreOffice
is installed on your device. LibreOffice is a separate program with its own
licence and privacy policy, and it runs on your device. PDF Studio does not
send anything to it beyond the file you asked it to convert.

## 10. Permissions and system access

PDF Studio runs with the privileges of the user who starts it. It does not
request administrator rights, elevated permissions, or access to files
outside the ones you open. It reads the files you choose, writes where you
choose, and keeps its own state in the directories listed in section 4.

## 11. Children

The application is a professional tool and is not directed at children under
13, or under the equivalent age in your jurisdiction. Because no personal
data is collected, the application does not knowingly collect data from
children.

## 12. Your choices and how to control local data

- Turn off **Remember recent files** in Settings to stop the recent-file
  library from being written.
- Clear the recent-file list from the sidebar.
- Delete the application data directory listed in section 4 to remove every
  local trace.
- Use `PDF_STUDIO_HOME` to keep all state in a directory you can delete
  yourself.

## 13. Retention

Local data is kept only on your device and only as long as you keep it. It is
deleted when you delete the files, clear the recent list, uninstall the
application and delete its data directory, or reset the device.

## 14. International transfers

None. No personal data is collected, so no data is transferred across
borders.

## 15. Security

Keeping your documents on your own device removes the largest category of
risk for document handling, but it is not a claim of certified security. Use
operating-system accounts, disk encryption and screen locking in the normal
way, and treat the machine as sensitive if the documents are.

## 16. Changes to this notice

The developer may update this notice. The version shipped with each release
controls for that release.

## 17. Contact

Developer: Sandeep Lohani
Contact: {CONTACT_EMAIL}
"""


LICENSING = f"""# PDF Studio - Licensing Policy

- **Last updated:** 29 November 2026
- **Applies to:** PDF Studio {__version__} and later
- **Developer:** Sandeep Lohani
- **Contact:** {CONTACT_EMAIL}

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
- [x] The public contact address `{CONTACT_EMAIL}` is configured for support.
- [ ] The application version, the About dialog and the installer metadata
      agree.
- [ ] The trade marks of third parties are used only descriptively, and the
      non-affiliation statement still reads correctly.
- [ ] The release note names the tag the binary was built from, and the
      matching source tarball is published.

## 14. Questions

Developer: Sandeep Lohani
Contact: {CONTACT_EMAIL}
"""


THIRD_PARTY_NOTICES = f"""# PDF Studio - Third-Party Notices

- **Last updated:** 29 November 2026
- **Applies to:** PDF Studio {__version__} and later

PDF Studio bundles and depends on the third-party components listed below.
Each component is used under its own licence. Those licences are reproduced
in the installers alongside this notice; the authoritative summary, with
per-component obligations, is `docs/THIRD_PARTY_INVENTORY.md`.

PDF Studio's own code is published under the **GNU Affero General Public
License, version 3** (AGPL-3.0-only), copyright (c) 2026 Sandeep Lohani. See
`LICENSE` and `NOTICE` at the root of the source tree. The licences below cover
the components only; they grant no rights in PDF Studio itself, and PDF
Studio's licence grants no rights in them.

## Notices

### PyMuPDF and MuPDF

Copyright (c) Artifex Software, Inc.

PyMuPDF is dual licensed: GNU Affero General Public License version 3, or an
Artifex Commercial Licence. MuPDF is licensed under the AGPL-3.0 or the
Artifex Commercial Licence. PDF Studio uses the AGPL-3.0 option, which is why
PDF Studio itself is released under AGPL-3.0. See
`docs/THIRD_PARTY_INVENTORY.md` and `docs/LICENSING.md`.

### Qt and PySide6

Copyright (c) The Qt Company Ltd. and other contributors.

Qt is available under the GNU Lesser General Public License version 3, and,
at your option, under version 2 of the GNU General Public License or version
3 of the GNU General Public License. PySide6 and shiboken6 are available
under LGPL-3.0, GPL-2.0 or GPL-3.0.

### Tesseract OCR

Copyright (c) 2007 Google Inc. and the Tesseract contributors.

Licensed under the Apache License, Version 2.0. The bundled binary is a
local build with Leptonica statically linked; that modification is disclosed
here.

### Leptonica

Copyright (c) 1999-2013 The Leptonica group.

Licensed under the BSD 2-Clause "Simplified" License.

### Tesseract language data (eng.traineddata)

Copyright (c) The Tesseract authors.

Distributed under the Apache License, Version 2.0, from the `tessdata_fast`
repository.

### RapidOCR

Copyright (c) 2020-2024 The RapidOCR authors.

Licensed under the Apache License, Version 2.0. The bundled ONNX model
files are covered by the same licence.

### ONNX Runtime

Copyright (c) Microsoft Corporation.

Licensed under the MIT License.

### OpenCV

Copyright (c) The OpenCV Authors.

Licensed under the Apache License, Version 2.0.

### Pillow

Copyright (c) 2010 by Jeffrey A. Clark and contributors.

Licensed under the MIT-CMU License.

### Lucide icons

Copyright (c) 2020-2024 Lucide Contributors.

Licensed under the ISC License. The notice header is embedded in each SVG
file.

### Other Python libraries

`pdf2docx` (MIT), `python-docx` (MIT), `openpyxl` (MIT), `python-pptx` (MIT),
`XlsxWriter` (BSD-2-Clause), `lxml` (BSD-3-Clause), `numpy` (BSD-3-Clause
and others), `pypdf` (BSD-3-Clause), `Shapely` (BSD-3-Clause), `pyclipper`
(MIT), `fonttools` (MIT), `termcolor` (MIT), `protobuf` (BSD-3-Clause),
`flatbuffers` (Apache-2.0), `networkx` (BSD-3-Clause), `tqdm` (MPL-2.0 and
MIT), `packaging` (Apache-2.0 or BSD-2-Clause), `PyYAML` (MIT), `psutil`
(BSD-3-Clause), `six` (MIT), `typing_extensions` (PSF-2.0), `tabulate` (MIT),
`pytesseract` (Apache-2.0).

Full copyright notices and licence texts are installed with the application.

## Developer contact

Sandeep Lohani - {CONTACT_EMAIL}
"""


DOCUMENT_TITLES = {
    "terms": "Terms of Use",
    "privacy": "Privacy Notice",
    "licensing": "Licensing Policy",
    "third-party-notices": "Third-Party Notices",
}


def documents() -> list[LegalDocument]:
    """Return every legal document the application can show, in order."""

    return [
        LegalDocument("terms", DOCUMENT_TITLES["terms"], TERMS),
        LegalDocument("privacy", DOCUMENT_TITLES["privacy"], PRIVACY),
        LegalDocument("licensing", DOCUMENT_TITLES["licensing"], LICENSING),
        LegalDocument(
            "third-party-notices",
            DOCUMENT_TITLES["third-party-notices"],
            THIRD_PARTY_NOTICES,
        ),
    ]
