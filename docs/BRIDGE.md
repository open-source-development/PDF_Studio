# Bridge protocol

`src/pdf_studio/bridge.py` exposes the PDF engine that already backs the Python
application to an external desktop shell, without the shell having to reimplement
any PDF logic. The bridge is deliberately thin: every method is a direct call
into the `PdfEngineDocument` adapter, and every reply is the plain dataclasses
from `core/types.py` rendered as JSON.

## Running it

From a source checkout, as a module:

```sh
python -m pdf_studio.bridge
```

From an installed or released PDF Studio, as a flag on the application itself —
the sidecar is part of the same bundle, so a client can spawn the binary it
already ships:

```sh
pdfstudio --bridge          # Linux / macOS binary
pdfstudio.exe --bridge      # Windows
```

Both speak exactly the same protocol. The flag is handled before any window,
Qt application object, or settings file is involved, so a client can also drive
the bridge on a machine with no display.

Or import and drive it directly, which is how the tests exercise it:

```python
from pdf_studio.bridge import Bridge

client = Bridge()
reply = client.op_open({"path": "/tmp/a.pdf"})
```

## Wire rules

One JSON object per line, in both directions. A request carries an `id`, a
`method`, and a `params` object:

```json
--> {"id": 1, "method": "open", "params": {"path": "/tmp/a.pdf"}}
<-- {"id": 1, "ok": true, "result": {"docId": "doc-1", "pageCount": 5, "pages": [...]}}
<-- {"id": 1, "ok": false, "error": "PdfPasswordRequired: This document requires a password."}
```

- A request without an `id` is a notification: it is executed and produces no
  reply, which lets a client fire one-way commands such as `close`.
- Every reply is a single line on stdout. Diagnostics and tracebacks go to
  stderr, so they can never corrupt the protocol stream.
- Tuples arrive as arrays and binary fields are base64 (`renderPage.samples`,
  `snapshot.bytes`).
- An unknown method, a malformed line, or a handler failure is an ordinary
  error reply: the loop never exits because of one request.
- When stdin closes, the loop closes every open document before exiting so no
  file handle survives the client.

## Document identity

`open` and `create` return a `docId` such as `doc-1`. Every other method takes
that `docId` and acts on the live engine document.

`describe` is the refresh path. It returns exactly the body of `open` — page
count, sizes, encryption, permissions, metadata, and every page with its
annotations and form fields — but without opening the file again. The state a
user has built up in memory (annotations, rotations, reordered pages, filled-in
form values) is kept, because the live document is described, not rebuilt.
Re-opening the same path is still possible when a fresh view of the file on disk
is genuinely wanted; `open` allocates a new `docId` and the old document stays
open until it is closed.

## Methods

Page-indexed methods number pages from zero. `pages` accepts a list of indexes
where the method applies to a selection.

### Lifecycle

| Method | Params | Result |
| --- | --- | --- |
| `open` | `path`, `password?` | The document description, with `docId`. |
| `describe` | `docId` | The current description of a live document. |
| `create` | `path`, `pages?`, `width?`, `height?`, `title?` | The description of the new document, opened. |
| `close` | `docId` | `{"closed": true}`. |
| `capabilities` | — | `engine`, engine `version`, and the sorted method names. |
| `ping` | — | `{"pong": true, "version": ...}`. |

### Rendering and text

| Method | Params | Result |
| --- | --- | --- |
| `renderPage` | `docId`, `page`, `zoom?`, `dpr?` | `width`, `height`, `stride`, base64 `samples`. |
| `pageText` | `docId`, `page` | `text`. |
| `search` | `docId`, `query` | `matches`: `page`, `rects`, `snippet`, `index`. |

### Page operations

| Method | Params | Result |
| --- | --- | --- |
| `rotatePages` | `docId`, `pages`, `delta?` | `pageCount`. |
| `deletePages` | `docId`, `pages` | `pageCount`. |
| `duplicatePages` | `docId`, `pages` | `pageCount`. |
| `reorderPages` | `docId`, `order` | `pageCount`. |
| `extractPages` | `docId`, `pages`, `output` | `output`. |

### Annotations

| Method | Params | Result |
| --- | --- | --- |
| `annotations` | `docId`, `page?` | `annotations`. |
| `addMarkup` | `docId`, `page`, `kind`, `quads` (or `rects`), `color?`, `opacity?`, `author?`, `content?` | `annotations`. |
| `addNote` | `docId`, `page`, `point`, `content`, `author?` | `annotations`. |
| `addText` | `docId`, `page`, `rect`, `text`, `fontSize?`, `color?`, `author?` | `annotations`. |
| `addShape` | `docId`, `page`, `rect`, `kind`, `width?`, `color?`, `author?` | `annotations`. |
| `addInk` | `docId`, `page`, `strokes`, `width?`, `color?`, `author?` | `annotations`. |
| `deleteAnnotation` | `docId`, `page`, `xref` | `annotations`. |
| `flattenAnnotations` | `docId` | `annotations`. |

### Forms, metadata, structure, and OCR

| Method | Params | Result |
| --- | --- | --- |
| `formFields` | `docId` | `fields`. |
| `setFormValue` | `docId`, `page`, `name`, `value` | `fields`. |
| `setMetadata` | `docId`, `metadata` | `metadata`. |
| `outline` | `docId` | `outline`. |
| `attachments` | `docId` | `attachments`. |
| `pagesNeedingOcr` | `docId` | `pages`. |
| `pageImageInfo` | `docId`, `page` | `info`. |

### Saving

| Method | Params | Result |
| --- | --- | --- |
| `save` | `docId`, `output?`, `keepEncryption?` | `{"saved": true, "path": ...}`. |
| `snapshot` | `docId` | Base64 `bytes` and `size`. |

## Errors

`BridgeError` replies carry the message text that should reach the user. A
password failure is reported with a stable prefix so a client can react to it,
for example `PdfPasswordRequired: This document requires a password.` Any other
unexpected failure is answered with `SomeError: message`, and the traceback is
printed to stderr for the log.

## Tests

`tests/test_bridge.py` drives the bridge exactly the way a client does: one
`Bridge`, one mutation at a time, plus the line-delimited loop for the
end-to-end cases. It covers the document description, live re-description,
identity and failure replies, and the shutdown guarantee.