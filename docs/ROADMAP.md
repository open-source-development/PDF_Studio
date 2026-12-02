# Roadmap

PDF Studio is a development preview of a local-first desktop PDF workspace. This
roadmap separates what is working in the repository from what is planned, what
depends on an external local tool, and what is deliberately not claimed.

The scope of the product is described in the README and the implementation
boundaries are explained in `docs/ARCHITECTURE.md`.

## 1. Current position

**Version:** 0.1.1 development preview  
**Platform tested:** Linux, offscreen Qt test runs and a local display smoke  
**Distribution:** self-contained Linux `.deb` and Windows `.msi` previews, and
macOS `.dmg`/`.pkg` installers built by the per-architecture CI jobs on
GitHub's macOS runners and published in the same release

### Working now

| Area | What works |
| --- | --- |
| Open / manage | File picker, drag-and-drop, multiple tabs, Start page, recent files, pin/remove/clear recents, SQLite persistence, password prompt for encrypted files, import files to PDF. |
| Read | Off-thread page rendering, continuous and single-page layouts, fit width/page, actual size, zoom, page entry, thumbnails, bookmarks, links, metadata, print dialog. |
| Search | Whole-document incremental search, match navigation, cancellation, stale-result protection. |
| Review | Text selection and highlight/underline/strikeout markup, notes, text boxes, ink, rectangles, stamps, annotation colour, comment list, flattening. |
| Organize | Page grid, multi-select, rotate, move, duplicate, delete, insert blank/PDF, append/merge, extract, split. |
| Edit (in-place) | Click a line of existing text to rewrite it, insert text, text boxes, and images, rotate pages, edit metadata, and find-and-replace text spans. Replacements are drawn in place; paragraph reflow is not offered. |
| Fill | AcroForm discovery and field editing, visual signature creation and placement, signature-field appearance placement. |
| Protect | AES-256/AES-128/RC4-128 password-protected copies, optional opening and separate owner passwords, permission presets and granular permissions, unlock copies with a known password, destructive redaction, metadata cleaning, sanitisation, watermark, page numbering, attachments. |
| Convert | PDF to Word (.docx), Excel (.xlsx), PowerPoint (.pptx), HTML (.html), PNG/JPEG, and text; Word, Excel, PowerPoint, text/Markdown/CSV, HTML and image import to PDF with batch and merge support; images to PDF; merge, split, compress a copy; OCR copy with Tesseract when installed or bundled RapidOCR. |
| Compare | Page-by-page text and rendered-pixel comparison (up to 250 pages per document), side-by-side dialog. |
| UI | Original light/dark themes, IBM Plex-first typography, local SVG icons, collapsible panels, contextual modes, status bar, keyboard shortcuts dialog, settings, and in-app minimize/maximize/close controls alongside native window decorations. The window opens maximised and can be restored from the title bar, the header button or Ctrl+Shift+M; the overflow menu offers no maximise entry. |
| Safety | Undo/redo snapshots, logical dirty state, atomic saves, `.bak` backups, save prompts on close, engine copy isolation for rendering/search/tasks, debounced crash-recovery copies with a startup recovery chooser, and external-change detection before overwrite. |

### Working with an external dependency

| Feature | Dependency | Current behaviour |
| --- | --- | --- |
| OCR | RapidOCR is bundled. Tesseract is optional (`tesseract` binary, `eng.traineddata`, and `pytesseract`). | Auto mode prefers Tesseract when available and falls back to RapidOCR. The OCR dialog shows which engine is ready; choosing Tesseract without it offers a one-click RapidOCR fallback. |
| Office to PDF | LibreOffice (`soffice` or `libreoffice`) is optional. | Preferred when installed. The built-in converter handles DOCX, XLSX, PPTX, text, HTML, and images; legacy DOC/XLS/PPT/ODT/ODS/ODP/RTF require LibreOffice. Layout fidelity is not guaranteed. |
| PDF to Office | `pdf2docx`, `python-docx`, `openpyxl`, `python-pptx` | Installed with the application. Word reconstructs editable content; Excel writes detected tables with a text fallback; PowerPoint uses page images; HTML keeps positioned editable text without embedded images. |

### Deliberately not claimed

- Cryptographic signatures, certificate-chain validation, trusted timestamps, or
  long-term signature validation.
- PDF/A or PDF/UA conformance, tagging, reading-order repair, or accessibility
  validation.
- Perfect editing of arbitrary PDFs, including reflowing existing body text.
  In-place find/replace is available, but it does not reflow paragraphs.
- Secure erasure of backups, snapshots, or copies outside the saved PDF.
- Protection against a hostile local user or a compromised operating system.
- Cloud sync, hosted signing, accounts, AI, or collaboration.
- Compliance with Adobe branding or pixel-identical Acrobat screens. PDF Studio
  is an independent product.

## 2. Release phases

### Phase 0 — Foundation (complete for the preview)

- Repository, virtual environment, PySide6/PyMuPDF/Pillow stack.
- Domain types, engine adapter, document session, error model.
- Isolated test home and synthetic PDF fixtures.
- Licensing note for PyMuPDF.
- Architecture notes, roadmap, and README.

**Gate:** the application starts, opens a PDF, renders it, and closes without
modifying the source.

### Phase 1 — Design system and shell (complete for the preview)

- Light/dark design tokens, typography, local icons, focus and state styling.
- Header, tab strip, mode bar, contextual toolbar, side panels, status bar.
- Start/recents screen and drag-and-drop.
- Empty, loading, success, warning, error, and disabled states for the main
  workflows.

**Gate:** all modes and workflow dialogs construct and show offscreen with no
runtime errors; light and dark screenshots are reviewed.

### Phase 2 — Reader MVP (functional preview)

- Lazy page rendering with a private engine copy.
- Continuous/single layouts, zoom, fit, rotation, page navigation.
- Text selection geometry, search, thumbnails, bookmarks, links, metadata.
- Recent files, print dialog, password handling.

**Gate:** a representative text PDF opens quickly, scrolls responsively, and
closes without changing bytes until the user saves.

### Phase 3 — Review and page operations (functional preview)

- Markup, notes, text boxes, ink, shapes, stamps.
- Comment/annotation properties panel.
- Page grid, reorder, rotate, duplicate, delete, insert, append, extract, split.
- Undo/redo and animated dirty indicators.
- Flatten annotations only after explicit confirmation.

**Gate:** every operation survives save/reopen; undo restores the prior content;
page count cannot become zero.

### Phase 4 — In-place editing, forms, and signatures (partial)

- Click-to-edit existing text spans; insert text and text boxes; place images;
  metadata editing; find and replace spans with undo.
- Fill supported AcroForm fields; choose, type, or draw a signature appearance;
  place it on a page or in a signature field.
- Honest UI copy that a visual signature is not a cryptographic signature.

**Remaining:**

- Object selection and movement for inserted content.
- Form creation/recognition, field calculations, validation rules, and data
  import/export.
- Accessible field names and tab order review.

**Gate for the next release:** the add-only limitation is explicit, signatures
are never presented as verified, and forms round-trip through save/reopen.

### Phase 5 — Security and destructive workflows (functional preview, review required)

- Destructive redaction through the engine, with a confirmation dialog.
- Encrypted copies with permission flags, metadata cleaning, sanitisation,
  attachment inspection, watermarking, page numbering.
- Atomic saves and backups.
- Crash-recovery copies, startup recovery chooser, and external-change checks.

**Remaining before a security claim:**

- Independent verification of redaction output with duplicate-content and
  metadata checks.
- Cryptographic signing and validation integration, if the product adds it.
- A documented threat model and hardening review for untrusted PDFs.
- PDF/A and PDF/UA validation through suitable third-party validators, with no
  conformance claim until they pass.
- Temp-file and backup cleanup policy review.

**Gate:** no "secure redaction", "verified signature", "PDF/A", or "PDF/UA"
claim appears in the product until the corresponding check is genuinely run.

### Phase 6 — Conversion, comparison, OCR, import, and Office export (functional preview)

- Local conversion adapters and copy-safe operations.
- Word, Excel, PowerPoint, text/CSV, HTML and image import with native fallback,
  batch output, optional merging, and optional LibreOffice.
- PDF-to-Word, PDF-to-Excel, PDF-to-PowerPoint, and PDF-to-HTML exports with
  progress and real-file tests.
- OCR copy path with a preflight dependency check and bundled RapidOCR fallback.
- Text plus rendered-pixel comparison with a side-by-side dialog.
- Compression presets, image export, text export, merge/split.

**Remaining:**

- Batch job center with per-file results, retry, and cancellation.
- OCR page preview/review and language-pack management.
- Better Word layout fidelity and native editable PowerPoint text; the current
  PowerPoint export uses one page image per slide.
- Comparison report export and ignore-whitespace/ignore-image options.
- Larger comparison limit with a progress/cancel policy.

**Gate:** missing dependencies are reported before work; partial success is
never presented as complete success.

### Phase 7 — Packaging and release engineering (in progress)

- Self-contained PyInstaller bundles for Linux, Windows, and macOS.
- Linux `.deb` with desktop entry, icons, PDF association, and optional
  Tesseract/LibreOffice enhancements.
- Windows `.msi` with Start-menu/desktop shortcuts, PDF “Open with” support, and
  an optional Authenticode signing hook.
- macOS `.dmg`/`.pkg` build script for Intel, Apple Silicon, and universal2
  bundles; the Intel and Apple Silicon installers are built by CI and
  published in the release, and the universal2 merge is still being made
  reliable.
- Automated self-containment verification that gates every installer build.
- Clean-machine upgrade, uninstall, and file-association tests.
- Dependency licence inventory and notices in the installer.
- Crash diagnostics and privacy controls.
- Code signing and release checksums.
- Automated CI with a Qt offscreen job and a curated PDF corpus.

**Gate:** a clean supported machine can install, open, edit, save, and uninstall;
the release includes limitations and licence notices.

## 3. Near-term backlog

Ordered by user risk and product value:

1. **Package and install the preview.** A source-only preview is not a usable
   desktop product for most users.
2. **Recovery hardening.** Add a process-kill recovery test, make snapshot writes
   asynchronous for very large files, and review the seven-day retention policy.
3. **OCR review and language packs.** Add a recognition preview, language-pack
   management, and preprocessing guidance; never write an empty OCR result.
4. **Accessibility pass.** Keyboard-only navigation for every workflow, visible
   focus, screen-reader labels, dialog order, and contrast checks in both themes.
5. **Large-document performance.** Measure startup, first page, scroll, search,
   and memory on hundreds/thousands of pages; bound caches and stale work.
6. **File-change and save review.** Cover read-only folders, network paths,
   backups on overwrite, disk-full errors, and interrupted saves.
7. **Batch job center.** Queue multiple conversions with per-file status rather
   than allowing only one background task.
8. **Compare reports.** Export a readable change report and add safe ignore
   options for whitespace and image-only changes.
9. **Crypto-signature research spike.** Evaluate PKI libraries, platform
   keystores, validation, timestamping, and legal claims before implementing.

## 4. Later / conditional

These are not commitments. They require separate design, licensing, security,
or validation work:

- Object-level editing and existing-text reflow with font/layout preservation.
- Form creation, recognition, calculations, and data export/import.
- Secure multi-document batch workflows and automation presets.
- PDF/A and PDF/UA validation and remediation.
- Cryptographic signing, timestamping, and long-term validation.
- OCR language packs and preprocessing (deskew, denoise) baked into a supported
  distribution.
- PDF-to-DOCX/XLSX/PPTX/HTML through tested adapters.
- Optional local AI summaries or grounded Q&A. If added, they must be opt-in,
  local or explicitly consented, and page-referenced; no document leaves the
  device by default.
- Optional cloud sync, sharing, and hosted signing only after the local product
  is dependable. They must never become prerequisites for local reading.

## 5. Definition of done for a future feature

A feature is not "done" because a dialog exists. It is done when:

- the exact behaviour, inputs, outputs, and unsupported cases are documented;
- empty, loading, success, failure, disabled, and cancellation states exist;
- input validation and a safe error path are implemented;
- source files remain unchanged unless the user approved an overwrite;
- destructive operations explain what is irreversible and where output goes;
- unit/integration tests include a realistic fixture and an edge case;
- expensive work is off the UI thread or explicitly measured and bounded;
- the feature either delivers its claim or reports the missing dependency;
- the README/roadmap limitations are updated.

## 6. Verification commands

```bash
# Automated suite (223 unit/service/UI tests at the time of this preview)
.venv/bin/python -m pytest

# Static checks
.venv/bin/python -m pyflakes src/pdf_studio tests scripts
.venv/bin/python -m compileall -q src

# End-to-end UI smoke with screenshots
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/smoke_workflows.py

# Regenerate the README screenshots (light and dark)
.venv/bin/python scripts/capture_screenshots.py

# Regenerate the synthetic fixtures
.venv/bin/python scripts/make_samples.py
```
