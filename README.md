# PDF Studio

A local-first, all-in-one desktop PDF workspace. Read, review, organise, fill,
sign, convert, compare, edit text in place, import Word/Excel/PowerPoint and
other files to PDF, unlock protected copies when the password is known, and
protect documents without forcing them through a cloud account.

PDF Studio is an independent product concept. It is not affiliated with Adobe.
Adobe Acrobat is referenced only as a category benchmark.

## Status

**0.1.0 development preview.** The reader, review, organise, form, visual
signature, protection-copy, unlock, redaction, metadata, attachment, import,
conversion, compare, in-place text replacement, Word/Excel/PowerPoint/HTML
export, print, crash-recovery, and external-change workflows are functional. The
preview is honest about what it does not do; a missing external dependency is
reported before any work is attempted.

There is no "start a blank document" command. PDF Studio edits and converts
finished documents; it is not a blank-page authoring tool, and it does not
carry a word processor's font, style, or list formatting. Use a word processor
for that, then import the result.

The window opens maximised so the workspace fills the screen. You can restore
it with the native title-bar button, the in-app header button, or Ctrl+Shift+M.
Maximising is a window control and is deliberately not offered from the
overflow (`...`) menu, whose Help section holds only Keyboard shortcuts,
Preferences, and About PDF Studio.

The application is developed and tested on Linux. Self-contained Linux `.deb`
and Windows `.msi` installers are built from this tree: they include Python, Qt,
PyMuPDF, ONNX Runtime and the RapidOCR models, so users do not install Python or
Tesseract separately. The macOS `.dmg`/`.pkg` build script is included, but a
working macOS artifact must be produced on macOS (or the included native CI
runner); PyInstaller cannot cross-build that bundle from Linux. Windows builds
are unsigned and may show SmartScreen's unknown-publisher warning until a
trusted code-signing certificate and reputation are applied.

## Quick start

The user only needs **Python 3.11+** installed. The launcher handles the rest:
it creates a `.venv` next to the project, installs the dependencies, and starts
the application.

```bash
python launcher.py
```

On systems where `python` is not on the PATH (common on Linux), use the
included wrappers:

```bash
./run.sh      # Linux and macOS
run.bat       # Windows
```

The launcher detects Windows, Linux, and macOS, and works no matter where the
project folder was extracted. It only reinstalls dependencies when
`requirements.txt` or `pyproject.toml` changes, so later launches start
immediately.

```bash
python launcher.py                 # set up (if needed) and start the app
python launcher.py --setup-only    # install everything, do not start the app
python launcher.py --reinstall     # force a fresh dependency install
python launcher.py --recreate      # rebuild the virtual environment
python launcher.py -- theme dark   # extra arguments are passed to the app
```

The first run downloads PySide6, PyMuPDF, the bundled OCR models, and the
Office export libraries (a few hundred MB), so it needs internet access and a
few minutes. Later runs need neither.

## What is in the preview

- **Home:** recents, pinned files, quick actions, drag-and-drop, open file,
  import files to PDF, merge, images to PDF, compare, settings.
  Dropping a document on the Start page or window routes PDFs to the reader and
  Word, Excel, PowerPoint, text, HTML and image files to the import dialog.
- **Read:** off-thread page rendering, continuous or single-page layout, fit
  width/page, zoom, page navigation, thumbnails, bookmarks, links, text
  selection, search, print, light/dark themes.
- **Comment:** highlight, underline, strikeout, notes, ink, rectangles, text
  boxes, stamps, colour, comment list, flattening.
- **Edit:** entering Edit mode arms click-to-edit, so clicking a line of existing
  text opens it for in-place rewriting. Add text, text boxes, images, rotate
  pages, edit metadata, find and replace text across a page or the document, and
  undo/redo. OCR copies open ready for this workflow. PDF text does not reflow
  like a Word paragraph; use PDF-to-Word export for true reflow editing.
- **Text placement is not a word processor.** Text boxes place plain text at a
  fixed size. There is no font picker, no bold/italic, and no bullet lists;
  those belong to document authoring, not to editing a finished PDF.
- **Organise:** page grid, multi-select, rotate, move, duplicate, delete, insert
  blank or PDF pages, append/merge, extract, split.
- **Fill & Sign:** AcroForm fields, typed or drawn signature appearance, place in
  a signature field or directly on a page. This is a visual appearance, not a
  cryptographic signature.
- **Convert:** PDF to Word (.docx), Excel (.xlsx), PowerPoint (.pptx), HTML
  (.html), PNG/JPEG, and text; import Word, Excel, PowerPoint, text/Markdown/
  CSV, HTML, and images to PDF with batch conversion and optional merging;
  images to PDF; merge, split, compress a copy; OCR copy with Tesseract when
  installed or the bundled RapidOCR fallback; and side-by-side comparison (up to
  250 pages per document).
- **Protect:** AES-256, AES-128, or RC4-128 password-protected copies; separate
  opening and owner passwords; permission presets plus granular printing,
  editing, copying, commenting, accessibility, and page-assembly permissions;
  destructive redaction, metadata cleaning, sanitisation, watermark, page
  numbering, embedded attachments. **Unlock PDF** writes an unprotected copy
  when the opening password is known; the original is never overwritten.
- **Recover:** debounced local recovery copies for unsaved work, a startup
  recovery chooser, and a File menu command to reopen it later. Encrypted
  documents stay encrypted in recovery and ask for their password again.
- **Stay safe on disk:** external-change detection for every open file, with an
  explicit overwrite/reload choice before Save can replace a newer version.

## Run it

Requires Python 3.11 or newer.

The one-command path (recommended for most users):

```bash
python launcher.py
```

To work on the source directly:

```bash
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pdf_studio
```

The installed console command is equivalent:

```bash
.venv/bin/pdf-studio
```

### Qt/PySide6 version note

`PySide6-Essentials` is pinned to `6.10.3`. On this Linux/Wayland target,
PySide6/Qt `6.12.0` renders dialog contents as horizontal scanlines; the defect
reproduces with a plain `QDialog`, so it is a Qt platform regression rather than
application styling. `6.10.3` is the validated release. Re-test dialogs on
Wayland before changing the pin.

You can open files at launch. PDFs open in the reader; importable documents
open the import dialog:

```bash
.venv/bin/python -m pdf_studio samples/welcome.pdf
```

### Optional local tools

These are not bundled. The application detects them and explains their absence
instead of pretending the workflow succeeded.

- **OCR:** RapidOCR is bundled and works without a system package. Auto mode
  prefers Tesseract when the `tesseract` binary, English language data, and
  `pytesseract` are installed, and falls back to RapidOCR otherwise. The OCR
  dialog shows which engine is ready before work starts.
- **Office to PDF:** LibreOffice (`soffice` or `libreoffice`) is optional. When
  it is installed, it is preferred for DOCX/XLSX/PPTX and is required for legacy
  DOC/XLS/PPT/ODT/ODS/ODP/RTF files. Without it, the built-in converter handles
  DOCX, XLSX, PPTX, text, Markdown, CSV/TSV, HTML, and images locally.
- **PDF to Office:** the Python packages `pdf2docx`, `python-docx`, `openpyxl`,
  and `python-pptx` are installed with the application. Word export reconstructs
  editable paragraphs/tables/images; Excel export writes detected tables (with a
  text fallback); PowerPoint export uses one page image per slide; HTML export
  preserves positioned, editable text but does not embed page images.

The UI uses IBM Plex Sans when it is installed and falls back to the platform's
sans-serif font otherwise. Icons are local SVGs.

## Safety model

- Opening or viewing a document does not modify it.
- Every supported edit goes through `DocumentSession`; the previous in-memory
  state is kept for Undo, with a bounded history.
- Saves are atomic: write a temporary PDF, validate it, then replace the
  destination. A `.bak` copy is made before overwriting when backups are enabled
  in Preferences.
- Normal saves of an encrypted PDF preserve its existing encryption dictionary,
  including the owner password, permission restrictions, and algorithm. The
  password used to open the file is not silently promoted to owner.
- Password protection and unlocking always write a separate copy. The source is
  never modified, and an unlocked copy cannot be saved over its protected
  original. Protected copies support AES-256, AES-128, and RC4-128, an optional
  opening password, a separate owner password, and granular permissions.
- Imported Word, Excel, PowerPoint, text, HTML, and image files are converted to
  new PDFs. Import never edits or deletes the source document.
- Save and Save As are distinct. A file already open in another tab cannot be
  silently overwritten by Save As.
- Redaction removes the underlying text and pixels, not just the visible area.
  The change is reversible with Undo until the document is saved; after saving,
  the selected content is not present in the saved file. Review the result before
  sharing it.
- OCR, Office-to-PDF conversion, PDF-to-Word/Excel/PowerPoint/HTML export,
  compression, merging, splitting, image export, text export, comparison, and
  protected-copy writing use immutable document snapshots and never mutate the
  open editing session.
- Recents store only paths, names, timestamps, and page counts in SQLite.
  Document content is not copied into the recents database.
- Recovery copies are temporary local files in the application-data directory.
  They are removed after Save, Discard, or a successful recovery, expire after
  seven days, and can be disabled in Preferences. Encrypted recovery copies keep
  the document's existing encryption; the password is never stored.
- The application polls open files for external changes. Save asks before
  overwriting a file that changed on disk, and offers to reload it instead.

## Known limitations

- **In-place text editing is not reflow editing.** Click a line to rewrite it, or
  use Find and replace to change matching spans across a page or the document.
  Long replacements may overlap nearby content. Reflowing arbitrary PDF
  paragraphs with font and layout preservation is a separate, much larger
  problem; export to Word for that workflow.
- **Digital signatures are visual only.** The application does not create
  cryptographic signatures, validate certificate chains, timestamp signatures, or
  provide long-term validation. Some PDF viewers may show a visual signature
  without treating it as trusted.
- **No PDF/A or PDF/UA conformance is claimed.** Validation/remediation adapters
  are not present, and there is no tag editor, reading-order repair, or
  accessibility validator.
- **OCR accuracy depends on scan quality.** RapidOCR is bundled; Tesseract is an
  optional system backend. OCR adds an invisible text layer and does not clean
  up the page image. The searchable copy opens automatically in Edit mode; the
  OCR layer stays invisible until a line is rewritten.
- **Unlocking needs the opening password.** If the PDF opens without a password
  but restricts permissions, the copy can be unlocked directly. A lost opening
  password cannot be recovered or bypassed. Permission restrictions are enforced
  by the viewer, not by a digital signature.
- **Office-to-PDF conversion depends on the source format.** The built-in
  converter handles DOCX, XLSX, PPTX, text, HTML, and images without external
  tools. Legacy DOC/XLS/PPT/ODT/ODS/ODP/RTF files require LibreOffice. Complex
  layouts, charts, macros, and embedded objects may render approximately.
- **PDF-to-Word/Excel/PowerPoint/HTML fidelity is approximate.** Word layout is
  reconstructed by `pdf2docx`; Excel uses detected tables and a text fallback;
  PowerPoint slides are page images, so slide text is not natively editable;
  HTML keeps positioned editable text but does not embed images.
- **Comparison is bounded to 250 pages per document.** It compares extractable
  text and rendered pixels page by page; the current result describes changed,
  unchanged, added, and removed pages rather than producing a legal diff.
- **Redaction is not a content-provenance audit.** It removes the selected
  underlying content from the saved PDF, but it does not search every external
  backup, prior version, or copy that may exist elsewhere.
- **Recovery is best-effort, not a full autosave service.** A recovery copy is
  written about 1.4 seconds after an edit. A crash in that window can lose the
  most recent change. Recovery copies are not a substitute for saving.
- **No cloud, account, AI, or collaboration features.** The current application
  has no document-upload path.
- **Not hardened as a sandbox for malicious PDFs.** It relies on PyMuPDF and Qt
  parsing; treat untrusted documents with normal caution.
- **Printing is synchronous after the print dialog.** Large documents may take
  time to spool.
- **Installer signing and clean-machine release testing are not complete.**
  The Linux and Windows installers are self-contained, but the Windows MSI is
  unsigned and does not yet have SmartScreen reputation. macOS artifacts require
  a macOS build runner. There is no automatic update channel.

## Architecture at a glance

```
PySide6 UI and contextual workspaces
  └── application commands, dialogs, and services
        ├── DocumentSession: undo/redo, logical dirty state, safe save
        ├── recovery snapshots and external-change detection
        ├── PyMuPDF engine adapter (the only PDF-library import)
        ├── render thread with a private document copy
        ├── cancellable search thread
        ├── background tasks for snapshots and conversions
        └── SQLite recents + INI settings
```

- UI code does not import the PDF engine.
- Rendering and search happen outside the UI thread.
- Saves write a temporary file, validate it, then replace the destination.
- Source documents are never modified by opening or viewing.

See `docs/ARCHITECTURE.md` for the module map, data flows, concurrency model, and
extension points.

## Samples and tests

Generate the deterministic synthetic fixtures:

```bash
.venv/bin/python scripts/make_samples.py
```

`scripts/smoke_workflows.py` drives the main window offscreen through protect,
unlock, import, watermark, metadata, attachment, image/signature placement,
redaction, the OCR missing-engine path and a real local OCR copy,
Word/Excel/PowerPoint/HTML export, split, merge, in-place find-and-replace,
save/backup, and reopen. It writes screenshots to a temporary folder:

```bash
QT_QPA_PLATFORM=offscreen .venv/bin/python scripts/smoke_workflows.py
```

Run the automated suite:

```bash
.venv/bin/python -m pytest
```

Run static checks:

```bash
.venv/bin/python -m pyflakes src/pdf_studio tests scripts
.venv/bin/python -m compileall -q src
```

Tests redirect all application state with `PDF_STUDIO_HOME` and run Qt offscreen.
The suite includes recovery-store, encrypted-recovery, external-change, and
recovery-dialog contracts.
Some tests are skipped when the relevant external engine is not installed. The
suite currently has 103 tests, including Office/HTML export, direct text-edit,
tab-close, home-layout, and text-replacement coverage.

## Documentation

- `docs/ARCHITECTURE.md` — implementation structure, state, threading, safety,
  storage, testing, and extension points.
- `docs/PRODUCT_BLUEPRINT.md` — extracted source product/UX/architecture
  blueprint.
- `docs/ROADMAP.md` — current capability matrix, release phases, near-term
  backlog, and definition of done.
- `docs/LICENSE_NOTES.md` — dependency licensing notes.

## Licensing

PyMuPDF is AGPL-3.0 or commercially licensed. A closed-source or commercial
distribution needs a licence review before shipping. Qt/PySide6, Tesseract,
LibreOffice, fonts, and any future packaging components also need their own
licence review. See `docs/LICENSE_NOTES.md`.
