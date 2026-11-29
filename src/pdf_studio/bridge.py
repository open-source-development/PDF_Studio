# PDF Studio - a local-first desktop PDF workspace.
#
# Copyright (C) 2026 Sandeep Lohani
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""JSON-RPC bridge for the Innovora Productivity Suite PDF Studio.

This module exposes the existing :class:`PdfEngineDocument` adapter over a
line-delimited JSON-RPC protocol on stdin/stdout so that the Tauri desktop
shell can drive the PDF engine without reimplementing it.

The bridge is deliberately thin: it owns no PDF logic of its own.  Every
operation is a direct call into the engine adapter that already backs the
Python application, and every reply is the plain dataclasses from
``core.types`` rendered as JSON.

Protocol
--------

One JSON object per line, in both directions::

    --> {"id": 1, "method": "open", "params": {"path": "/tmp/a.pdf"}}
    <-- {"id": 1, "ok": true, "result": {...}}
    <-- {"id": 1, "ok": false, "error": "The password is incorrect."}

Requests without an ``id`` are notifications and receive no reply.

Every reply is written to stdout as a single line; diagnostics go to stderr so
they can never corrupt the protocol stream.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import traceback
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# Allow running straight from a source checkout without installing the
# package, so the sidecar can be launched from the repository.  The package
# lives in `<repo>/src/pdf_studio`, so `<repo>/src` is the import root.
_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC_ROOT = os.path.dirname(_HERE)
if os.path.isdir(os.path.join(_SRC_ROOT, "pdf_studio")) and _SRC_ROOT not in sys.path:
    sys.path.insert(0, _SRC_ROOT)

from pdf_studio.core.errors import PdfError  # noqa: E402
from pdf_studio.core.types import Metadata  # noqa: E402
from pdf_studio.engines.pymupdf_engine import PdfEngineDocument  # noqa: E402


class BridgeError(Exception):
    """An error that is reported to the client instead of crashing the bridge."""


def _jsonable(value: Any) -> Any:
    """Convert engine values into JSON-serialisable structures."""
    if is_dataclass(value) and not isinstance(value, type):
        # ``asdict`` only reports stored fields, so computed properties (such
        # as the stable ``key`` used by the frontend) are added explicitly.
        result = {k: _jsonable(v) for k, v in asdict(value).items()}
        key = getattr(value, "key", None)
        if isinstance(key, str):
            result.setdefault("key", key)
        return result
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (bytes, bytearray)):
        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, set):
        return sorted(_jsonable(v) for v in value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


class Bridge:
    """Holds the open documents and dispatches RPC methods."""

    def __init__(self) -> None:
        # Each open document gets an id so several PDFs can be worked on at
        # once, exactly like tabs in the Python application.
        self._documents: Dict[str, PdfEngineDocument] = {}
        self._counter = 0

    # ---------------------------------------------------------------- helpers
    def _next_id(self) -> str:
        self._counter += 1
        return f"doc-{self._counter}"

    def _document(self, params: Dict[str, Any]) -> PdfEngineDocument:
        doc_id = params.get("docId")
        if not doc_id:
            raise BridgeError("A docId is required for this operation.")
        doc = self._documents.get(str(doc_id))
        if doc is None:
            raise BridgeError(f"Unknown document id: {doc_id}")
        return doc

    @staticmethod
    def _pages(params: Dict[str, Any]) -> List[int]:
        raw = params.get("pages") or []
        return [int(p) for p in raw]

    # ------------------------------------------------------------- lifecycle
    def _describe(
        self, doc: PdfEngineDocument, doc_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """The full description of an already-open document.

        This is the reply body of both ``open`` and ``describe``.  A client that
        wants to see the effect of a change used to have to call ``open`` again
        from disk, and every ``open`` builds a *new* engine document, which threw
        away the annotations, rotations and page reorderings the user had just
        made.  Re-describing the live document is what keeps them.
        """
        security = doc.security_info()
        # Build pages array with annotations and form fields for each page
        all_fields = doc.form_fields()
        pages = []
        for page_idx in range(doc.page_count):
            page_width, page_height = doc.page_size(page_idx)
            page_annotations = doc.annotations(page_idx)
            page_fields = [f for f in all_fields if f.page == page_idx]
            pages.append({
                "page": page_idx,
                "width": page_width,
                "height": page_height,
                "annotations": _jsonable(page_annotations),
                "formFields": _jsonable(page_fields),
            })
        return {
            "docId": doc_id,
            "path": doc.path,
            "fileName": Path(str(doc.path)).name,
            "pageCount": doc.page_count,
            "pageSizes": _jsonable(doc.page_sizes),
            "fileSize": doc.file_size(),
            "pdfVersion": doc.pdf_version(),
            "encrypted": bool(security.encrypted),
            "passwordRequired": bool(security.password_required),
            "encryption": security.encryption,
            "permissions": security.permissions,
            "metadata": _jsonable(self._metadata_of(doc)),
            "pages": _jsonable(pages),
        }

    def op_open(self, params: Dict[str, Any]) -> Dict[str, Any]:
        path = params.get("path")
        if not path:
            raise BridgeError("A path is required.")
        password = params.get("password") or None
        try:
            doc = PdfEngineDocument(path=str(path), password=password)
        except PdfError as exc:
            # Password and corruption problems are meaningful to the UI, so
            # they travel as a normal error reply with a stable code.
            code = getattr(exc, "code", None) or type(exc).__name__
            raise BridgeError(f"{code}: {exc}") from exc
        doc_id = self._next_id()
        self._documents[doc_id] = doc
        return self._describe(doc, doc_id)

    def op_describe(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Re-describe an open document without discarding its state.

        The reply is identical to ``open`` except that no new engine document is
        built, so every in-memory change made since the document was opened is
        reflected and kept.
        """
        doc = self._document(params)
        doc_id = str(params.get("docId"))
        return self._describe(doc, doc_id)

    def op_close(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        doc.close()
        self._documents.pop(str(params.get("docId")), None)
        return {"closed": True}

    @staticmethod
    def _metadata_of(doc: PdfEngineDocument) -> Metadata:
        try:
            return doc.metadata()
        except Exception:  # noqa: BLE001 - metadata is best effort
            return Metadata()

    # -------------------------------------------------------------- rendering
    def op_render_page(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = int(params.get("page", 0))
        zoom = float(params.get("zoom", 1.0))
        dpr = float(params.get("dpr", 1.0))
        rendered = doc.render_page(page, zoom, dpr=dpr)
        return {
            "width": rendered.width,
            "height": rendered.height,
            "stride": rendered.stride,
            "samples": base64.b64encode(rendered.samples).decode("ascii"),
        }

    def op_page_text(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = int(params.get("page", 0))
        return {"text": doc.page_text(page)}

    def op_search(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        query = str(params.get("query", ""))
        if not query:
            return {"matches": []}
        matches: List[Dict[str, Any]] = []
        for page in range(doc.page_count):
            for match in doc.search_page(page, query):
                matches.append(
                    {
                        "page": page,
                        "rects": _jsonable(match.rects),
                        "snippet": match.snippet,
                        "index": match.index,
                    }
                )
        return {"matches": matches}

    # ------------------------------------------------------- page operations
    def op_rotate_pages(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        pages = self._pages(params)
        delta = int(params.get("delta", 90))
        if pages:
            doc.rotate_pages(pages, delta)
        return {"pageCount": doc.page_count}

    def op_delete_pages(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        pages = self._pages(params)
        doc.delete_pages(pages)
        return {"pageCount": doc.page_count}

    def op_duplicate_pages(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        pages = self._pages(params)
        # Duplicate in reverse document order so earlier insertions do not
        # shift the page indexes of the pages still to be copied.
        for page in sorted(pages, reverse=True):
            doc.duplicate_page(page)
        return {"pageCount": doc.page_count}

    def op_reorder_pages(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        order = [int(p) for p in (params.get("order") or [])]
        if order:
            doc.reorder_pages(order)
        return {"pageCount": doc.page_count}

    def op_extract_pages(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        pages = self._pages(params)
        output = params.get("output")
        if not output:
            raise BridgeError("An output path is required.")
        doc.extract_pages(pages, str(output))
        return {"output": str(output)}

    # ------------------------------------------------------------ annotations
    def op_annotations(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = params.get("page")
        items = doc.annotations(int(page) if page is not None else None)
        return {"annotations": _jsonable(items)}

    def op_add_markup(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = int(params.get("page", 0))
        kind = str(params.get("kind", "highlight"))
        quads = params.get("quads") or params.get("rects") or []
        color = tuple(params.get("color") or (0.96, 0.75, 0.26))
        opacity = float(params.get("opacity", 0.65))
        author = str(params.get("author", "You"))
        content = str(params.get("content", ""))
        doc.add_markup(page, quads, kind, color=color, author=author, content=content, opacity=opacity)
        return {"annotations": _jsonable(doc.annotations(page))}

    def op_add_note(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = int(params.get("page", 0))
        point = tuple(params.get("point") or (0.0, 0.0))
        content = str(params.get("content", ""))
        author = str(params.get("author", "You"))
        doc.add_note(page, point, content, author=author)
        return {"annotations": _jsonable(doc.annotations(page))}

    def op_add_text(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Add a free-text annotation (a text box)."""
        doc = self._document(params)
        page = int(params.get("page", 0))
        rect = [float(v) for v in (params.get("rect") or [])]
        if len(rect) != 4:
            raise BridgeError("A text box needs a rectangle.")
        text = str(params.get("text", ""))
        author = str(params.get("author", "You"))
        color = tuple(params.get("color") or (0.13, 0.12, 0.10))
        font_size = float(params.get("fontSize", 12.0))
        doc.add_freetext(page, rect, text, author=author, font_size=font_size, color=color)
        return {"annotations": _jsonable(doc.annotations(page))}

    def op_add_shape(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Add a rectangle, ellipse, line or arrow annotation."""
        doc = self._document(params)
        page = int(params.get("page", 0))
        rect = [float(v) for v in (params.get("rect") or [])]
        if len(rect) != 4:
            raise BridgeError("A shape needs a rectangle.")
        kind = str(params.get("kind", "rectangle"))
        color = tuple(params.get("color") or (0.85, 0.33, 0.26))
        author = str(params.get("author", "You"))
        width = float(params.get("width", 1.5))
        doc.add_shape(page, rect, kind, color=color, author=author, width=width)
        return {"annotations": _jsonable(doc.annotations(page))}

    def op_add_ink(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Add a freehand ink annotation."""
        doc = self._document(params)
        page = int(params.get("page", 0))
        strokes = params.get("strokes") or []
        color = tuple(params.get("color") or (0.84, 0.24, 0.20))
        author = str(params.get("author", "You"))
        width = float(params.get("width", 1.6))
        doc.add_ink(page, strokes, color=color, author=author, width=width)
        return {"annotations": _jsonable(doc.annotations(page))}

    def op_delete_annotation(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = int(params.get("page", 0))
        xref = int(params.get("xref", 0))
        doc.delete_annotation(page, xref)
        return {"annotations": _jsonable(doc.annotations(page))}

    def op_flatten_annotations(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        doc.flatten_annotations()
        return {"annotations": _jsonable(doc.annotations())}

    # ------------------------------------------------------------------ forms
    def op_form_fields(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        return {"fields": _jsonable(doc.form_fields())}

    def op_set_form_value(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = int(params.get("page", 0))
        name = str(params.get("name", ""))
        value = params.get("value")
        doc.set_form_value(page, name, value)
        return {"fields": _jsonable(doc.form_fields())}

    # -------------------------------------------------------------- metadata
    def op_set_metadata(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        fields = params.get("metadata") or {}
        metadata = Metadata(
            title=str(fields.get("title", "")),
            author=str(fields.get("author", "")),
            subject=str(fields.get("subject", "")),
            keywords=str(fields.get("keywords", "")),
            creator=str(fields.get("creator", "")),
            producer=str(fields.get("producer", "")),
            creation_date=str(fields.get("creationDate", "")),
            mod_date=str(fields.get("modDate", "")),
            format=str(fields.get("format", "PDF")),
        )
        doc.set_metadata(metadata)
        return {"metadata": _jsonable(metadata)}

    def op_outline(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        return {"outline": _jsonable(doc.outline())}

    def op_attachments(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        return {"attachments": _jsonable(doc.attachments())}

    # ------------------------------------------------------------------- OCR
    def op_pages_needing_ocr(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        return {"pages": [int(p) for p in doc.pages_needing_ocr()]}

    def op_page_image_info(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        page = int(params.get("page", 0))
        return {"info": _jsonable(doc.page_image_info(page))}

    # ------------------------------------------------------------------ save
    def op_save(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        output = params.get("output")
        target = str(output) if output else doc.path
        if not target:
            raise BridgeError("The document has no path to save to.")
        # Preserve the existing encryption dictionary when the document was
        # opened with a password, so an owner password and permission bits
        # survive an ordinary save.
        doc.save_to(target, keep_encryption=bool(params.get("keepEncryption", True)))
        return {"saved": True, "path": target}

    def op_snapshot(self, params: Dict[str, Any]) -> Dict[str, Any]:
        doc = self._document(params)
        data = doc.snapshot()
        return {
            "bytes": base64.b64encode(data).decode("ascii"),
            "size": len(data),
        }

    # ----------------------------------------------------------------- misc
    def op_ping(self, params: Dict[str, Any]) -> Dict[str, Any]:
        return {"pong": True, "version": _version()}

    def op_create(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Create a new, empty PDF and open it.

        The studio needs a real PDF file, not a placeholder, so the new
        document is written by the engine itself.
        """
        path = params.get("path")
        if not path:
            raise BridgeError("A path is required.")
        pages = int(params.get("pages", 1))
        if pages < 1:
            pages = 1
        width = float(params.get("width", 595.0))
        height = float(params.get("height", 842.0))
        title = str(params.get("title", ""))
        try:
            import fitz  # type: ignore

            out = fitz.open()
            try:
                for _ in range(pages):
                    out.new_page(width=width, height=height)
                if title:
                    out.set_metadata({"title": title})
                out.save(str(path))
            finally:
                out.close()
        except Exception as exc:  # noqa: BLE001 - engine errors are normalised
            raise BridgeError(f"Could not create the PDF: {exc}") from exc
        return self.op_open({"path": str(path), "password": None})

    def op_capabilities(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Report what the engine can do, so the UI can adapt."""
        return {
            "engine": "pymupdf",
            "version": _version(),
            "capabilities": sorted(_METHODS),
        }


def _version() -> str:
    try:
        import fitz  # type: ignore

        return str(getattr(fitz, "__doc__", "") and getattr(fitz, "VersionBind", ""))
    except Exception:  # noqa: BLE001 - version reporting is best effort
        return ""


#: method name -> unbound implementation on :class:`Bridge`.
_METHODS: Dict[str, Callable[[Bridge, Dict[str, Any]], Any]] = {
    "ping": Bridge.op_ping,
    "capabilities": Bridge.op_capabilities,
    "create": Bridge.op_create,
    "open": Bridge.op_open,
    "describe": Bridge.op_describe,
    "close": Bridge.op_close,
    "renderPage": Bridge.op_render_page,
    "pageText": Bridge.op_page_text,
    "search": Bridge.op_search,
    "rotatePages": Bridge.op_rotate_pages,
    "deletePages": Bridge.op_delete_pages,
    "duplicatePages": Bridge.op_duplicate_pages,
    "reorderPages": Bridge.op_reorder_pages,
    "extractPages": Bridge.op_extract_pages,
    "annotations": Bridge.op_annotations,
    "addMarkup": Bridge.op_add_markup,
    "addNote": Bridge.op_add_note,
    "addText": Bridge.op_add_text,
    "addShape": Bridge.op_add_shape,
    "addInk": Bridge.op_add_ink,
    "deleteAnnotation": Bridge.op_delete_annotation,
    "flattenAnnotations": Bridge.op_flatten_annotations,
    "formFields": Bridge.op_form_fields,
    "setFormValue": Bridge.op_set_form_value,
    "setMetadata": Bridge.op_set_metadata,
    "outline": Bridge.op_outline,
    "attachments": Bridge.op_attachments,
    "pagesNeedingOcr": Bridge.op_pages_needing_ocr,
    "pageImageInfo": Bridge.op_page_image_info,
    "save": Bridge.op_save,
    "snapshot": Bridge.op_snapshot,
}


def serve(stdin: Optional[Any] = None, stdout: Optional[Any] = None) -> int:
    """Run the bridge loop until stdin is closed."""
    source = stdin if stdin is not None else sys.stdin
    sink = stdout if stdout is not None else sys.stdout
    bridge = Bridge()

    for line in source:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError as exc:
            _write(sink, {"ok": False, "error": f"Malformed request: {exc}"})
            continue

        if not isinstance(request, dict):
            _write(sink, {"ok": False, "error": "A request must be a JSON object."})
            continue

        request_id = request.get("id")
        method = str(request.get("method", ""))
        params = request.get("params") or {}
        if not isinstance(params, dict):
            params = {}

        handler = _METHODS.get(method)
        if handler is None:
            if request_id is not None:
                _write(sink, {"id": request_id, "ok": False, "error": f"Unknown method: {method}"})
            continue

        try:
            result = handler(bridge, params)
            payload = {"id": request_id, "ok": True, "result": _jsonable(result)}
        except BridgeError as exc:
            payload = {"id": request_id, "ok": False, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - never kill the bridge
            traceback.print_exc(file=sys.stderr)
            payload = {"id": request_id, "ok": False, "error": f"{type(exc).__name__}: {exc}"}

        if request_id is not None:
            _write(sink, payload)

    # Close every open document so PyMuPDF releases its file handles.
    for doc in list(bridge._documents.values()):  # noqa: SLF001 - owned by us
        doc.close()
    return 0


def _write(sink: Any, payload: Dict[str, Any]) -> None:
    sink.write(json.dumps(payload, separators=(",", ":")))
    sink.write("\n")
    sink.flush()


def main() -> int:
    return serve()


if __name__ == "__main__":
    raise SystemExit(main())
