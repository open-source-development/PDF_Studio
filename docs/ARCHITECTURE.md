# Architecture

PDF Studio 0.1.0 is a local-first desktop PDF workspace built with Python 3.11+,
PySide6, PyMuPDF, Pillow, and SQLite. It is one application with contextual
workspaces, not a collection of separate tools.

This document describes the implementation that exists in the repository. The
scope of the product and the gap between what is planned and what is shipped
are tracked in `docs/ROADMAP.md`.

## 1. Design constraints

- **Desktop first.** The document engine runs on the user's machine. There is no
  account, upload step, or cloud dependency in the current application.
- **Reader first.** Opening, rendering, zooming, selecting text, and searching
  are the highest-priority paths. One page is never rendered just because the
  document was opened.
- **One workspace.** Tabs, side panels, modes, tools, and dialogs share a single
  application shell and one visual system.
- **UI never manipulates PDF internals.** PDF-library calls are confined to the
  engine adapter and the services that receive immutable document snapshots.
- **Expensive work is off the UI thread.** Rendering, search, OCR, conversion,
  comparison, and copy-writing run outside the widget thread. Printing uses a
  platform dialog and renders pages on demand; that path is currently
  synchronous once the user starts the job.
- **Edits are reversible until saved.** Mutating commands create an in-memory
  snapshot for Undo and mark the session dirty.
- **Saves are atomic.** A temporary file is written, validated, and only then
  replaces the destination. The previous destination can be retained as `.bak`.
- **Limitations are explicit.** Visual signatures are labelled as appearances,
  not cryptographic signatures. OCR and office conversion report missing local
  dependencies before doing work; modern Office, text, HTML, and image import
  stay available without LibreOffice. No PDF/A or PDF/UA conformance is claimed.

## 2. Runtime layers

```text
MainWindow, tabs, HomeView
  └── DocumentWorkspace
        ├── DocumentViewer / OrganizeView
        ├── LeftPanel / RightPanel
        ├── RenderService thread (private PdfEngineDocument copy)
        └── SearchController thread (private copy or path)
  └── application commands (workflows, dialogs, validation)
        ├── DocumentSession
        │     ├── undo / redo snapshots and dirty state
        │     └── PdfEngineDocument adapter
        ├── Conversion / compare / print services
        │     └── BackgroundTask threads with immutable snapshots
        └── RecentStore (SQLite) + Settings (INI) + logs
```

The UI imports domain types, sessions, and services. It does not import
`pymupdf` or `pdf_studio.engines.pymupdf_engine`. The engine adapter translates
PyMuPDF objects into the plain dataclasses in `core/types.py`.

## 3. Package map

| Path | Responsibility |
| --- | --- |
| `src/pdf_studio/main.py` | QApplication bootstrap, command-line files, theme, logging, exception hook, file-open events. |
| `src/pdf_studio/theme.py` | Palette tokens, stylesheet, light/dark application themes. |
| `src/pdf_studio/icons.py` | Local SVG icon loading and palette recolouring. |
| `src/pdf_studio/core/document.py` | `DocumentSession`: document lifecycle, command wrappers, undo/redo, dirty tracking, save orchestration. |
| `src/pdf_studio/core/types.py` | Frozen domain records shared by UI, services, and engine: text, search, annotations, forms, metadata, attachments, links, dimensions. |
| `src/pdf_studio/core/errors.py` | Normalised password, corruption, and operation errors. |
| `src/pdf_studio/core/paths.py` | Application-data, cache, and log locations, with `PDF_STUDIO_HOME` override for tests and portable runs. |
| `src/pdf_studio/bridge.py` | Line-delimited JSON-RPC sidecar that exposes the engine adapter to an external desktop shell; no PDF logic of its own. See `docs/BRIDGE.md`. |
| `src/pdf_studio/engines/pymupdf_engine.py` | The only PDF-library import: open/authenticate, render, text and selection geometry, annotations, forms, attachments, page operations, redaction, metadata, save, OCR text layers, conversion helpers. |
| `src/pdf_studio/services/render.py` | Per-workspace render thread and stale-request handling. |
| `src/pdf_studio/services/search.py` | Cancellable, incremental background search. |
| `src/pdf_studio/services/threads.py` | Worker thread ownership and safe reaping helpers. |
| `src/pdf_studio/services/tasks.py` | Generic `BackgroundTask` QThread for conversions and comparisons. |
| `src/pdf_studio/services/conversions.py` | Snapshot-safe copy, split, compress, OCR, image, text, merge, Office-to-PDF, protect, inspect-security, and decrypt workflows. |
| `src/pdf_studio/services/document_import.py` | Word/Excel/PowerPoint, text, HTML, and image import to PDF, with a native fallback and optional LibreOffice. |
| `src/pdf_studio/services/office_export.py` | Local PDF-to-Word, PDF-to-Excel, PDF-to-PowerPoint, and PDF-to-HTML exports from immutable snapshots. |
| `src/pdf_studio/services/compare.py` | Text and rendered-pixel document comparison. |
| `src/pdf_studio/services/printing.py` | Platform print-dialog setup for the current session snapshot. |
| `src/pdf_studio/storage/recent.py` | SQLite recent-file library (paths and timestamps only). |
| `src/pdf_studio/storage/recovery.py` | Temporary crash-recovery snapshots and manifests, with seven-day expiry and restrictive permissions. |
| `src/pdf_studio/storage/settings.py` | INI-backed preferences with typed defaults. |
| `src/pdf_studio/ui/main_window.py` | Application shell, tabs, modes, toolbars, commands, workflows, task integration, search UI, theme switching, shutdown. |
| `src/pdf_studio/ui/workspace.py` | One open document: viewer/organizer stack, render service, thumbnails, search source, save/close coordination. |
| `src/pdf_studio/ui/viewer.py` | Page layout, rendering requests, text selection, tools, link handling, find highlights, redaction selection. |
| `src/pdf_studio/ui/organize.py` | Virtualised page grid, selection, reorder, rotate, insert, extract, delete. |
| `src/pdf_studio/ui/panels.py` | Thumbnails, bookmarks, comments, attachments, form fields, document properties. |
| `src/pdf_studio/ui/dialogs.py` | Password, metadata, merge, images, import, split, protect, unlock, compression, signature, note, text, watermark, numbering, redaction, OCR, export, find/replace, recovery, settings, about, shortcuts. |
| `src/pdf_studio/ui/chrome.py` | Header with in-app minimize/maximize/close controls, mode bar, contextual toolbar, status bar, page field. |
| `src/pdf_studio/ui/home.py` | Start page, recents, pinned files, quick actions. |
| `src/pdf_studio/ui/compare.py` | Side-by-side comparison dialog. |
| `tests/` | Unit, service, UI-contract, and offscreen main-window tests. |
| `scripts/make_samples.py` | Deterministic synthetic PDF and image fixtures. |
| `scripts/smoke_workflows.py` | Manual offscreen end-to-end workflow smoke. |
| `scripts/render_legal_docs.py` | Regenerates the bundled licence and legal texts. |

## 4. Document session and undo

`DocumentSession` owns one `PdfEngineDocument` and is the only route for
document changes.

- **Open.** The adapter opens the file, raises `PdfPasswordRequired` when
  authentication is needed, and rejects zero-page/corrupt input. The session
  caches page sizes used by layout before a render completes.
- **Commands.** Methods such as `add_markup`, `rotate_pages`, `redact`, and
  `set_metadata` call `_run()`. `_run()` takes a snapshot, executes the engine
  operation, pushes an undo entry, and emits `contentChanged(structural)`.
  Structural changes mean page count, order, or size changed; the UI rebuilds
  more extensively in that case. `replace_text()` uses the same snapshot and
  undo discipline, but only records history when at least one span changed, so
  a no-match search leaves a clean document clean.
- **Undo/redo.** Undo entries contain a label and document bytes. The history is
  bounded to 12 entries and 192 MiB. Redo is cleared by a new edit. Restoring an
  entry rebuilds the engine and invalidates render/search state through the
  revision counter. History snapshots of encrypted documents are themselves
  encrypted, so undo/redo keeps the original protection intact.
- **Dirty state.** PyMuPDF serialization bytes are not stable across snapshots,
  so dirty state uses logical state tokens rather than byte hashes. Each
  history position gets a token; saving records the current token. Undo can
  therefore return to the saved state and correctly clear the dirty indicator.
- **Source identity.** A session caches the source file's size and nanosecond
  mtime when opened or saved. `source_status()` compares that signature with the
  file on disk and returns `ok`, `changed`, `missing`, or `untracked`. The cached
  signature is updated after Save and after an explicit reload.
- **Recovery restore.** `DocumentSession.recover()` builds a modified session
  from a recovery snapshot. It keeps the original path when possible, asks for a
  password for encrypted snapshots, and never marks the restored copy as saved.
- **Encryption.** The password used to open a document is retained for session
  operations. A normal save of an authenticated encrypted PDF uses
  `PDF_ENCRYPT_KEEP` to preserve the file's existing encryption dictionary,
  including the owner password, user password, algorithm, and permission bits.
  The user password is never promoted to owner. Only the Protect workflow
  changes encryption settings, and it always writes a separate copy. The engine
  caches the file's encryption/needs-password flags at open time: reading
  PyMuPDF's live `needs_pass` after authentication invalidates the key used by a
  later `PDF_ENCRYPT_KEEP` save, producing unreadable text and metadata.
- **Close.** The workspace is stopped before the session is closed so queued
  render, thumbnail, and timer work cannot touch a closed engine.

Page operations are validated at the session layer where needed; for example, a
document cannot be reduced to zero pages. A failed engine operation restores the
pre-operation snapshot so the in-memory document remains usable.

### In-place text replacement

`PdfEngineDocument.replace_text()` is an Acrobat-style, non-reflowing edit. It
walks text spans from `page.get_text("dict")`, removes matching spans with
redaction annotations (without painting a white box), and redraws the replacement
at the original baseline using the nearest built-in font, the original size and
colour, and a horizontal scale when the replacement is longer than the original
span. The operation is available from Edit → Find and replace text (`Ctrl+H`).
It is not a paragraph editor: long replacements can overlap nearby content, and
PDF text remains positioned glyphs rather than a flowing document model. Word
export is the path for true reflow editing.

The Edit toolbar also has a click-to-edit tool. `text_span_at()` resolves the
span under the pointer, and `replace_span()` redacts only that span before
drawing the replacement at the same baseline. Both paths share the same fit and
font-selection helper, and the session records an `Edit text` undo entry only
when the text actually changed.

## 5. Rendering

Each `DocumentWorkspace` creates one `RenderService`.

- The render thread owns a private `PdfEngineDocument` built from the session
  snapshot. The UI thread never calls rendering on the live session.
- `set_document(revision, data)` replaces the worker copy when the revision
  changes.
- Every request carries a token, page, zoom, device-pixel ratio, kind (`page` or
  `thumb`), and revision. Results from a stale revision or superseded token are
  ignored by the viewer.
- Page images are requested lazily for the visible page and nearby pages.
  Thumbnails use the same service at a lower zoom.
- Rendered images are converted to `QImage` on the worker and returned through
  signals. The UI applies them to page widgets; it does not keep an unbounded
  full-resolution cache.
- `RenderService.stop()` quits the render thread and is called before the
  session closes.

The layout supports continuous scrolling and single-page mode. Fit-width and
fit-page choices are recalculated when the viewport, zoom, or page set changes.

### Thread ownership rule

Worker threads are owned by the application, never by a widget, and are deleted
only after they have stopped.

- A `QThread` destroyed while it is still running aborts the whole process, so
  a workspace that is closed mid-render must not take its worker with it.
- `QThread.finished` connected straight to `deleteLater` is only safe when the
  thread object lives in the thread it runs. `services/threads.py` provides
  `thread_owner()` and `reap_on_finish()`, which wait for the worker and then
  delete it from the owner's thread.
- `MainWindow.shutdown()` stops the search controller and every render service.
  It runs on close, on `aboutToQuit`, and when the window is collected.

## 6. Search

`SearchController` runs a `_SearchThread` for the active document.

- Search accepts either a path or in-memory snapshot, plus a password for
  encrypted files.
- Each search has a generation number. Results from a superseded generation are
  dropped even if they arrive late.
- Matching scans page by page and emits page results incrementally, so the user
  can navigate before the full document is finished. The current UI caps a
  result set at 1,000 matches.
- Cancellation sets a thread event; the controller waits for the thread to stop
  and ignores later signals. Closing a workspace cancels search before detaching
  panel sessions.
- The controller may be destroyed while a search runs. The worker keeps itself
  alive and deletes itself once it has finished.
- Search is text-layer search. A scanned page without OCR has no matches.

## 7. Background jobs

Long copy-producing workflows use `BackgroundTask`, a QThread that accepts a
callable and provides `progress`, `done`, and `failed` signals.

- The callable receives immutable document bytes captured on the UI thread. It
  never reads the live `DocumentSession`, document widgets, or UI state.
- Results are plain values such as paths, counts, and size tuples. The UI
  callback may open a result or show a toast; it runs on the UI thread.
- Only one background task is allowed at a time in the current preview. This
  avoids unbounded concurrency and ambiguous status reporting.
- Progress is shown in the status bar. Failures surface a specific message;
  partial success is not reported as full success.
- OCR, Office-to-PDF conversion, document import, PDF-to-Word/Excel/PowerPoint/
  HTML export, comparisons, merges, splits, image export, PDF creation from
  images, compression, text export, protected-copy writing, and decryption all
  run through this path. Protected, unlocked, and OCR copies never mutate the
  open session.

## 8. Saving, recovery, and file safety

`PdfEngineDocument.save_to()` implements the atomic path:

1. Create a temporary PDF in the destination directory with `mkstemp`.
2. Serialize to the temporary file (optionally AES-256 encrypted).
3. Re-open the temporary file and verify it has at least one page.
4. Replace the destination with `os.replace`.
5. Delete the temporary file on any failure.

`DocumentSession.save_as()` copies an existing destination to `.bak` first when
the backup setting is enabled. The engine writes the new file atomically. On
success the session updates its path and saved token; on failure the old file
remains in place and the session stays modified.

Save and Save As are distinct. Save writes to the session path; Save As prompts
for a new destination and refuses to overwrite a file already open in another
tab. Untitled documents always prompt. A normal save of an authenticated,
encrypted document reuses the existing encryption dictionary through
`PDF_ENCRYPT_KEEP`, so the owner password, permission restrictions, and
encryption algorithm survive the save. New protection copies use AES-256
(default), AES-128, or RC4-128, and accept an optional opening password, a
separate owner password, and a permission bit field.

Organizer page extraction routes its output through the main window's shared
output guard, so it also refuses a target already open in a tab and asks before
replacing an existing file.

### Crash recovery

- `RecoveryStore` writes one PDF snapshot and one JSON manifest per open modified
  document under the application-data directory. Writes use a sibling temporary
  file and `os.replace`; the directory is mode `0700` and files are `0600` on
  POSIX.
- A debounced timer schedules a snapshot about 1.4 seconds after the last
  content change. Save, clean close, and Discard remove the entry. Entries older
  than seven days are pruned on the next scan.
- Encrypted documents are snapshotted with their existing encryption dictionary,
  not decrypted. The password is never written to the manifest. Recovery asks
  for it again.
- On startup the application offers a recovery chooser. The same chooser is
  available from File → Recover unsaved work (`Ctrl+Shift+O`). Recovered
  documents open as modified and retain their source path when it is not already
  open in another tab.
- Recovery is best-effort. A crash before the debounce fires can lose the most
  recent edit; it is not a substitute for Save.

### External changes

- The main window polls open files every two seconds while the preference is
  enabled. When a source changes or disappears, the tab and header show the
  state and a non-blocking toast appears.
- Before Save would replace a changed file, the user must choose Overwrite,
  Reload from disk, or Cancel. Reload discards the in-memory version and reopens
  the source; a failed reload leaves the session untouched.

## 9. UI composition

`MainWindow` owns the shell and a tab per open document. Tab 0 is the Start page.
The shell consists of:

- compact header with document identity, dirty indicator, search, theme,
  preferences, overflow menu, and in-app minimize/maximize/close controls. The
  native window-manager controls remain available and the window keeps its
  native maximise button, so the window can be maximised with the native
  title-bar button, the in-app header button, or Ctrl+Shift+M. Maximising is a
  window control and is intentionally absent from the overflow menu: its Help
  section contains only Keyboard shortcuts, Preferences and About PDF Studio;
- tab strip, shown when documents are open;
- mode bar: Home, Read, Comment, Edit, Organize, Convert, Fill & Sign, Protect;
- contextual toolbar whose contents come from the active mode and active tool;
- left panel: thumbnails, bookmarks, comments, attachments, search;
- centre stack: Home, reader, or organizer;
- right panel: document properties, annotation properties, form fields;
- status bar: page entry, layout, zoom, fit controls, and current status.

Mode behaviour:

| Mode | Main tools / commands |
| --- | --- |
| Home | Open, import to PDF, recent/pinned files, merge, images to PDF, compare, settings. |
| Read | Select/pan, rotate page, find, continuous/single layout, details, print. |
| Comment | Highlight, underline, strikeout, note, ink, rectangle, text box, stamp, colour, flatten. |
| Edit | Select, add text, text box, place image, undo/redo, rotate, metadata. |
| Organize | Page grid, rotate/move/duplicate/delete, insert blank/PDF, merge into, extract, read page. |
| Convert | PDF to images/text, split, compress, OCR, protect copy, unlock copy, merge, images to PDF, import files to PDF, local office conversion. |
| Fill & Sign | Form fields, visual signature placement, flatten, metadata. |
| Protect | Select/redact, protect copy, unlock copy, metadata, watermark, page numbers, clean metadata, sanitize, attach. |

Panels are collapsible and their widths persist. The active mode and per-tab mode
are remembered for the session. The right panel refreshes properties without
stealing focus while a form field is being edited. Old panel widgets are hidden
before deferred deletion so a refresh cannot paint the previous panel behind the
new one.

The visual system is original: IBM Plex Sans-first typography, a warm neutral
palette, a teal accent, local Lucide SVG icons, and explicit light/dark palettes.
There are no Adobe branding assets and no pixel copy of Acrobat screens.

## 10. Security, privacy, and destructive operations

- **Local by default.** The current code performs no document uploads and has no
  account or telemetry path. Recents store file paths, names, timestamps, and
  page counts in SQLite; they do not copy document content.
- **Passwords.** Opening an encrypted PDF prompts for a password. The password
  is held in memory for the session. Normal saves preserve the existing
  encryption dictionary, including an owner password the app may not know.
  Protected copies support AES-256, AES-128, and RC4-128, optional opening
  passwords, separate owner passwords, permission presets, and granular PDF
  permission bits. Unlocking writes a separate unprotected copy after the
  password is verified; it never overwrites the source. Passwords are not
  logged.
- **Redaction.** Redaction is applied with the engine's destructive redaction
  API: selected text is removed, image pixels in the region are replaced, and
  touched line art is removed. The dialog requires explicit acknowledgement.
  The in-memory change is reversible with Undo until the file is saved; after
  saving, the redacted content is not present in the saved file. This is not a
  claim that every possible duplicate or external backup has been sanitised.
- **Metadata cleaning.** "Clean" removes metadata, XMP, embedded files, and
  scripts through the engine. "Sanitize" removes attachments and links while
  keeping page content.
- **Signatures.** The signature tool creates a PNG appearance (typed or drawn)
  and places it on the page or in a signature field. It does not create a
  cryptographic signature, validate a certificate chain, or protect a signed
  original from modification. The UI says so.
- **Active content.** The application does not execute embedded PDF JavaScript
  as part of its workflows. Links and attachments are treated as data.
- **Temporary files.** Atomic writes use hidden sibling files and clean them on
  failure. Logs contain operational messages and stack traces, not document text
  or passwords by default.

## 11. Capability boundaries

| Area | Current implementation | Honest boundary |
| --- | --- | --- |
| Existing body-text editing | Not offered | Add-text, text boxes, images, annotations, and page operations are supported. Reflowing arbitrary PDF text is not. |
| OCR | Copy workflow using a local Tesseract binary, if installed | This environment has no `tesseract` binary or language data. The UI reports that and writes no OCR output. |
| PDF encryption and unlocking | AES-256/AES-128/RC4-128 copies, owner/user passwords, permission bits, known-password removal | A lost opening password is not recoverable. Permissions are viewer-enforced. |
| Office and document import | Built-in DOCX/XLSX/PPTX, text, HTML, and image conversion; optional LibreOffice for Office formats and required for legacy binary formats | Complex layouts and embedded objects may render approximately. LibreOffice is not bundled. |
| Digital signatures | Visual appearance only | No cryptographic signing, certificate validation, timestamping, or long-term validation. |
| PDF/A, PDF/UA | Not validated | No conformance is claimed. There is no tag editor or validator. |
| Redaction | Destructive engine redaction plus explicit confirmation | Save the document to make it permanent. Review the output before sharing. |
| Comparison | Text plus rendered-pixel comparison for up to 250 pages per document | Not a semantic/legal diff; heavily image-based documents compare visually. |
| Cloud, collaboration, AI | Not present | No data leaves the device through this application. |
| Crash recovery | Debounced local snapshots, startup recovery chooser, seven-day expiry | Best-effort only; a crash before the debounce can lose the latest edit. Recovery is not an autosave that overwrites the source. |
| External changes | Two-second poll of open files; explicit overwrite/reload choice before Save | The check is advisory. A file can still change between the check and the replace. |

The implementation also relies on the security posture of PyMuPDF and Qt for
parsing untrusted files. The preview is not a hardened sandbox for malicious
documents.

## 12. Storage and configuration

`PDF_STUDIO_HOME` redirects all application state. Tests set it before importing
application modules. Otherwise locations follow platform conventions:

- Linux: `$XDG_DATA_HOME/pdf-studio` (fallback `~/.local/share/pdf-studio`);
- Windows: `%APPDATA%/PDFStudio`;
- macOS: `~/Library/Application Support/PDFStudio`.

Files:

- `settings.ini` — QSettings INI: theme, reading layout, backups, recents
  privacy, window geometry, panel widths.
- `library.db` — SQLite `recent` table; only paths, names, timestamps, pinned
  state, and page counts.
- `recovery/` — temporary PDF snapshots and JSON manifests for unsaved work.
  Removed after Save/Discard/recovery and pruned after seven days.
- `logs/pdf-studio.log` — rotating operational log.

Document content is never stored in the library database.

## 13. Testing and verification

The automated suite runs with `QT_QPA_PLATFORM=offscreen` and an isolated
`PDF_STUDIO_HOME`:

```bash
.venv/bin/python -m pytest
```

It covers:

- `tests/test_document.py` — open/close, dirty tokens, bounded undo/redo,
  save/backup/reopen, encryption preservation, metadata, forms, page deletion
  guard, and external save marking.
- `tests/test_operations.py` — markup, notes, redaction content removal,
  watermark/page numbering, attachments, sanitisation, image placement, text
  insertion.
- `tests/test_services.py` — compare statuses and truncation, conversions,
  encryption methods, permission-only protection and decryption, native
  document import and batch merging, protected copies, split/merge, OCR
  missing-engine, scan fixture, search completion/cancellation/stale signals.
- `tests/test_ui.py` — chrome widgets, all workflow dialogs, import/unlock
  dialog behaviour, split/range and protection semantics, page field, status
  bar, offscreen main-window startup and drop routing.
- `tests/test_recovery.py` — recovery-store round trips and expiry, encrypted
  recovery, external-change detection and reload, recovery-dialog selection, and
  main-window recovery write/clear behaviour.

Two additional manual scripts are kept for visual and integration checks:

```bash
.venv/bin/python scripts/smoke_workflows.py
.venv/bin/python scripts/make_samples.py
```

The workflow smoke drives protect, unlock, import, watermark, metadata,
attachment, image and signature placement, redaction through the viewer signal,
OCR's missing-engine path, save, backup, and reopen. It writes screenshots to a
temporary directory.

Static checks used for the preview:

```bash
.venv/bin/python -m pyflakes src/pdf_studio tests scripts
.venv/bin/python -m compileall -q src
```

## 14. Extending the application

- **New engine.** Keep the `PdfEngineDocument` shape used by `DocumentSession`,
  return the dataclasses in `core/types.py`, and keep PDF-library imports out of
  the UI. Run the document, operation, and service tests against the new adapter.
- **New document command.** Add a session method that uses `_run()`, expose
  plain inputs/results, and let the UI call it. If it changes page structure,
  emit `structural=True`.
- **New copy/conversion workflow.** Capture `session.snapshot_bytes()` on the UI
  thread, call a pure function in `services/`, run it through `BackgroundTask`,
  and return plain data. Never pass the live session or a widget to the worker.
- **New panel content.** Use the existing `RightPanel`/`LeftPanel` refresh
  helpers and hide before deferred deletion. Avoid rebuilding form widgets while
  a field has focus.
- **New destructive operation.** Add a confirmation that names what is
  irreversible and where output goes; keep Undo available until save; add a
  test proving the underlying content is actually removed.
