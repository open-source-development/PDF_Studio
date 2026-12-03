# Changelog

All notable changes to PDF Studio are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Nothing yet.

## [0.1.1] — 2026-12-03

A packaging release. The application code is unchanged; what changed is the
bundle: the minimum operating system each installer actually needs, and the
checks that keep it that way.

### Fixed

- **macOS installers now run on the macOS versions they promise.** The 0.1.0
  Apple Silicon bundle shipped 100 Mach-O files that required macOS 15, so it
  refused to start on Big Sur through Sonoma even though its installer claimed
  macOS 11.0. The Apple Silicon bundle now runs on macOS 11.0 (Big Sur) and
  the Intel bundle on macOS 10.15 (Catalina), which is what the download
  table has always promised. There were two causes. The dependency set: the
  wheels that were resolved for the bundle carried slices that target a newer
  macOS than the bundle's own deployment target — each architecture now has
  its own pinned dependency set, PySide6-Essentials 6.4.3 for Intel and 6.7.3
  for Apple Silicon, with PyMuPDF, OpenCV, ONNX Runtime and NumPy pinned to
  matching versions. And the bundled Tesseract runtime: it was staged from
  Homebrew, and Homebrew builds its formulas for the current macOS release,
  so the staged `libzstd` alone required macOS 15. The runtime is now
  compiled from source, statically, with the deployment target of the
  bundle — zlib and libpng included — and no Homebrew library is linked into
  the installer at all. Every Mach-O file in the bundle is checked against
  the floor for its architecture before the installer is written, and the
  staged Tesseract is checked the same way before it even reaches the
  bundle.
- **The Linux installer is built again.** The build job runs inside an
  `ubuntu:22.04` container, and that image ships no Python at all, so the
  job failed before it could build anything. The interpreter now comes from
  the deadsnakes PPA through a script that the CI job and the container
  image share, so the two cannot drift apart.
- **Each macOS bundle contains only its own architecture.** The wheels that
  ship universal2 binaries are now thinned to the architecture being built,
  so the Intel installer carries no Apple Silicon code and the Apple Silicon
  installer carries no Intel code.
- **The Linux bundle now starts on Ubuntu 22.04 as well as Ubuntu 24.04.**
  The 0.1.0 bundle was frozen on Ubuntu 24.04 and needed glibc 2.38, so it
  would not start on Ubuntu 22.04. It is now built on Ubuntu 22.04 and needs
  only glibc 2.35, and the build fails if any file in it needs a newer glibc.

### Added

- **A dependency-floor gate that runs before every macOS build.** The wheel
  closure for each architecture is resolved and inspected on Linux, so a
  dependency that would raise the minimum macOS version is caught in minutes
  instead of after a full macOS build.
- **A GUI regression test for the installed Linux bundle.** The frozen
  application is started, its document bridge is driven through opening,
  rendering, searching and describing a document, and the graphical launch is
  checked for a clean log.
- **A universal2 macOS build** that runs natively on both architectures, and
  a release job that attaches it once the merge succeeds.
- **Application screenshots** in the light and dark themes, captured from the
  real application.

### Changed

- The release pipeline takes the tag from a workflow input, so the installers
  for an existing release can be rebuilt without moving a tag.
- A broken release can now be withdrawn by the pipeline itself. The releases
  to retire are listed in `.github/retire-releases.txt`, and the workflow
  deletes them and their assets with its own token once the corrected release
  exists. The git tag of a retired release is kept, and the release of the
  current run is never retired by its own run.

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
- **JSON-RPC bridge.** A line-delimited JSON-RPC sidecar that exposes the
  engine to an external desktop shell: open, describe, annotate, rotate,
  reorder, fill forms and save. `describe` re-reads a document the client
  already holds open, so in-memory annotations, rotations, page reorderings
  and filled-in form values survive a refresh instead of being silently
  dropped by a re-open. Every shipped binary serves it through
  `pdfstudio --bridge`, without a separate Python installation and without
  starting the GUI. The wire rules, document identity and the full method
  catalogue are documented in `docs/BRIDGE.md`.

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

[Unreleased]: https://github.com/open-source-development/PDF_Studio/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/open-source-development/PDF_Studio/compare/v0.1.0...v0.1.1
# The v0.1.0 release was withdrawn because its Apple Silicon installer
# required macOS 15 and did not start on the systems it promised. The tag
# is kept, so the source of that version stays reachable.
[0.1.0]: https://github.com/open-source-development/PDF_Studio/tree/v0.1.0
