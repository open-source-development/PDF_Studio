# Changelog

All notable changes to PDF Studio are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Bridge `describe` method.** A client can re-read the description of a
  document it already holds open — page count, sizes, encryption, permissions,
  metadata, annotations and form fields — without opening the file again. The
  reply is the body of `open` with the existing `docId`, so in-memory
  annotations, rotations, page reorderings and filled-in form values survive a
  refresh instead of being silently dropped by a re-open. The protocol, the
  wire rules, and the full method catalogue are documented in
  `docs/BRIDGE.md`.
- **Bridge test suite.** `tests/test_bridge.py` drives the bridge the way a
  client does — one mutation at a time, plus the line-delimited loop — covering
  the document description, live re-description, document identity, password
  and unknown-method failures, notifications, and the shutdown guarantee that
  no file handle survives the client.
- **The released binaries serve the bridge.** `pdfstudio --bridge` runs the
  sidecar on stdin/stdout without starting the GUI, and the module is now part
  of every frozen bundle, so a client can spawn the binary it already ships
  instead of depending on a source checkout.

## [0.1.0] — 2026-11-29

The first public development preview. Everything below was built, tested and
packaged from this repository.

### Added

- **Reader.** Off-thread page rendering, continuous and single-page layouts, fit
  width/page, actual size, zoom, page navigation, thumbnails, bookmarks, links,
  text selection, incremental whole-document search with cancellation, print
  dialog, and light/dark themes.
- **Review and markup.** Text selection with highlight, underline and strikeout,
  notes, ink, rectangles, text boxes, stamps, annotation colours, a comment
  list and flattening.
- **In-place text editing.** Click-to-edit rewrites a line of existing text
  where it sits on the page. Find and replace works across a page or the whole
  document. Every edit is undoable.
- **Organising.** Page grid with multi-select, rotate, move, duplicate, delete,
  insert blank or PDF pages, append/merge, extract and split.
- **Forms and signatures.** AcroForm field discovery and editing, typed or
  drawn visual signatures, placement in a signature field or directly on a
  page. This is a visual appearance, not a cryptographic signature.
- **Conversion.** PDF to Word, Excel, PowerPoint, HTML, PNG/JPEG and text.
  Word, Excel, PowerPoint, text/Markdown/CSV, HTML and image import to PDF with
  batch conversion and optional merging. Images to PDF, merge, split, and
  compression of a copy.
- **OCR.** Scanned-page detection, an OCR copy with an invisible text layer,
  and a local OCR backend: Tesseract when it is installed, bundled RapidOCR
  otherwise. The dialog shows which engine is ready before work starts.
- **Protection.** AES-256, AES-128 and RC4-128 password-protected copies,
  separate opening and owner passwords, permission presets plus granular
  printing, editing, copying, commenting, accessibility and page-assembly
  permissions, destructive redaction, metadata cleaning, sanitisation,
  watermark, page numbering and attachments. An unlock command writes an
  unprotected copy when the opening password is known; the original is never
  overwritten.
- **Comparison.** Page-by-page text and rendered-pixel comparison, up to 250
  pages per document, shown side by side.
- **Recovery and safety.** Debounced local recovery copies, a startup recovery
  chooser, atomic saves, `.bak` backups, a save prompt on close, and
  external-change detection before an overwrite.
- **Packaging.** A self-contained Linux `.deb` that depends on `libc6` only, a
  portable `.tar.xz` and `.tar.gz`, and a Windows `.msi`. Every bundle carries
  its own Python, Qt, PyMuPDF, ONNX Runtime, RapidOCR models and a native
  Tesseract 5.5.1 runtime.
- **CI.** Per-platform build workflows for Linux, Windows and macOS, including
  the three macOS architectures and a release job that publishes the
  installers, `SHA256SUMS` and `RELEASE.txt`.

### Licensing

- The whole project is released under the **GNU Affero General Public License,
  version 3** (AGPL-3.0-only). PyMuPDF is AGPL-3.0 or commercially licensed
  and is linked into the shipped application, so the AGPL option was chosen and
  the application was put under the same licence.
- The Corresponding Source is published with every binary: GitHub generates the
  source archives for the release tag automatically, and each release note
  names the tag its binaries were built from. See `NOTICE`.
- `LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICES` and the documents under `docs/`
  ship inside every installer and portable archive.

### Known limitations

See the "Known limitations" section of the README. In short: in-place editing
is not reflow editing, signatures are visual only, no PDF/A or PDF/UA
conformance is claimed, OCR accuracy depends on scan quality, and the Windows
installer is unsigned.

[Unreleased]: https://github.com/open-source-development/PDF_Studio/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/open-source-development/PDF_Studio/releases/tag/v0.1.0
