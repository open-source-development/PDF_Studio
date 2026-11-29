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

"""The JSON-RPC bridge: replies, identity of live documents, and the loop.

The bridge is the published contract for an external desktop shell, so these
tests drive it exactly the way a client does: a fresh :class:`Bridge`, one
mutation at a time, and the line-delimited protocol for the end-to-end cases.
"""

from __future__ import annotations

import io
import json
import sys

import pytest

import pdf_studio.bridge as bridge_module
from pdf_studio.bridge import Bridge, BridgeError, serve
from pdf_studio.services.conversions import protect_copy


# ------------------------------------------------------------------ fixtures
@pytest.fixture
def bridge() -> Bridge:
    """A bridge with no documents, exactly like a freshly spawned sidecar."""
    client = Bridge()
    yield client
    for doc in list(client._documents.values()):  # noqa: SLF001 - releasing handles
        doc.close()


@pytest.fixture
def opened(bridge, sample_copy):
    """Open one document through the bridge and return ``(bridge, docId)``."""

    def open_document(name: str = "welcome.pdf") -> tuple[Bridge, str]:
        reply = bridge.op_open({"path": str(sample_copy(name))})
        return bridge, str(reply["docId"])

    return open_document


# -------------------------------------------------------------------- opening
def test_open_returns_a_full_description(opened):
    bridge, doc_id = opened("welcome.pdf")
    reply = bridge.op_describe({"docId": doc_id})

    assert reply["docId"] == doc_id
    assert reply["fileName"] == "welcome.pdf"
    assert reply["pageCount"] == 5
    assert len(reply["pageSizes"]) == 5
    assert len(reply["pages"]) == 5
    assert [page["page"] for page in reply["pages"]] == [0, 1, 2, 3, 4]
    for page in reply["pages"]:
        assert page["width"] > 0 and page["height"] > 0
        assert page["annotations"] == []
    assert reply["fileSize"] > 0
    assert reply["pdfVersion"].startswith("PDF")
    assert reply["encrypted"] is False
    assert reply["passwordRequired"] is False
    assert isinstance(reply["metadata"], dict)
    assert isinstance(reply["permissions"], int)


def test_open_hands_out_sequential_document_ids(bridge, sample_copy):
    first = bridge.op_open({"path": str(sample_copy("welcome.pdf"))})
    second = bridge.op_open({"path": str(sample_copy("project-form.pdf"))})
    assert first["docId"] == "doc-1"
    assert second["docId"] == "doc-2"
    assert first["fileName"] == "welcome.pdf"
    assert second["fileName"] == "project-form.pdf"


def test_open_without_a_path_is_an_error(bridge):
    with pytest.raises(BridgeError, match="A path is required"):
        bridge.op_open({})


def test_open_reports_a_wrong_password_with_a_stable_code(
    bridge, samples_dir, tmp_path
):
    data = (samples_dir / "welcome.pdf").read_bytes()
    protected = tmp_path / "locked.pdf"
    protect_copy(data, str(protected), user_password="open sesame")

    with pytest.raises(BridgeError, match="^PdfPasswordRequired"):
        bridge.op_open({"path": str(protected)})

    with pytest.raises(BridgeError, match="The password is incorrect"):
        bridge.op_open({"path": str(protected), "password": "wrong"})


def test_open_with_the_right_password_describes_the_encryption(
    bridge, samples_dir, tmp_path
):
    data = (samples_dir / "welcome.pdf").read_bytes()
    protected = tmp_path / "locked.pdf"
    protect_copy(data, str(protected), user_password="open sesame")

    reply = bridge.op_open({"path": str(protected), "password": "open sesame"})
    assert reply["encrypted"] is True
    # ``passwordRequired`` is cached from the file before authentication, so a
    # protected document reports True whether or not the client supplied the
    # password: the flag describes the file, not the current request.
    assert reply["passwordRequired"] is True
    assert reply["encryption"]
    assert reply["pageCount"] == 5


# ------------------------------------------------------------------ describing
def test_describe_reflects_mutations_made_since_the_open(opened):
    bridge, doc_id = opened("welcome.pdf")
    original = bridge.op_describe({"docId": doc_id})
    assert bridge.op_rotate_pages({"docId": doc_id, "pages": [0], "delta": 90}) == {
        "pageCount": 5
    }

    markup = bridge.op_add_markup(
        {
            "docId": doc_id,
            "page": 1,
            "kind": "highlight",
            "quads": [[10.0, 10.0, 210.0, 30.0]],
            "content": "Read this first",
            "author": "Reviewer",
        }
    )
    assert markup["annotations"]

    reply = bridge.op_describe({"docId": doc_id})
    width, height = reply["pageSizes"][0]
    assert (width, height) == (original["pageSizes"][0][1], original["pageSizes"][0][0])
    page_one = reply["pages"][1]
    assert len(page_one["annotations"]) == 1
    assert page_one["annotations"][0]["content"] == "Read this first"


def test_describe_answers_about_the_live_document_bridging_both_the_id_and_the_state(
    opened,
):
    bridge, doc_id = opened("project-form.pdf")
    fields = bridge.op_form_fields({"docId": doc_id})["fields"]
    assert fields, "the sample form must have fields"

    field = fields[0]
    bridge.op_set_form_value(
        {"docId": doc_id, "page": field["page"], "name": field["name"], "value": "Filled in"}
    )

    reply = bridge.op_describe({"docId": doc_id})
    described = [
        item
        for page in reply["pages"]
        for item in page["formFields"]
        if item["name"] == field["name"]
    ]
    assert described and described[0]["value"] == "Filled in"


def test_describe_keeps_changes_that_a_second_open_of_the_same_file_would_lose(
    bridge, sample_copy
):
    """The regression ``describe`` exists to fix.

    Re-opening the file from disk was the old way to refresh the view, and every
    open built a new engine document, so unsaved annotations were silently
    dropped.
    """
    path = sample_copy("welcome.pdf")
    live = str(bridge.op_open({"path": str(path)})["docId"])
    bridge.op_add_markup(
        {
            "docId": live,
            "page": 2,
            "kind": "highlight",
            "quads": [[10.0, 10.0, 210.0, 30.0]],
            "content": "kept in memory only",
        }
    )

    reply = bridge.op_describe({"docId": live})
    assert len(reply["pages"][2]["annotations"]) == 1

    fresh = str(bridge.op_open({"path": str(path)})["docId"])
    assert bridge.op_describe({"docId": fresh})["pages"][2]["annotations"] == []


def test_describe_does_not_build_a_new_engine_document(opened):
    bridge, doc_id = opened("welcome.pdf")
    engine_document = bridge._documents[doc_id]  # noqa: SLF001 - identity check

    before = bridge.op_describe({"docId": doc_id})
    after = bridge.op_describe({"docId": doc_id})

    assert bridge._documents[doc_id] is engine_document  # noqa: SLF001
    assert before == after


def test_describe_reports_page_deletions(opened):
    bridge, doc_id = opened("compare-after.pdf")
    assert bridge.op_describe({"docId": doc_id})["pageCount"] == 3
    bridge.op_delete_pages({"docId": doc_id, "pages": [1]})

    reply = bridge.op_describe({"docId": doc_id})
    assert reply["pageCount"] == 2
    assert len(reply["pageSizes"]) == 2


def test_describe_reports_reordered_pages(opened):
    bridge, doc_id = opened("compare-after.pdf")
    original = bridge.op_describe({"docId": doc_id})
    bridge.op_reorder_pages({"docId": doc_id, "order": [2, 0, 1]})

    reply = bridge.op_describe({"docId": doc_id})
    assert reply["pageSizes"][0] == original["pageSizes"][2]
    assert reply["pageSizes"][1] == original["pageSizes"][0]


def test_describe_requires_a_document_id(bridge):
    with pytest.raises(BridgeError, match="docId is required"):
        bridge.op_describe({})


def test_describe_rejects_an_unknown_document(bridge):
    with pytest.raises(BridgeError, match="Unknown document id: doc-9"):
        bridge.op_describe({"docId": "doc-9"})


def test_describe_after_close_is_an_error(bridge, sample_copy):
    doc_id = str(bridge.op_open({"path": str(sample_copy("welcome.pdf"))})["docId"])
    bridge.op_close({"docId": doc_id})
    assert doc_id not in bridge._documents  # noqa: SLF001 - lifecycle check

    with pytest.raises(BridgeError, match="Unknown document id"):
        bridge.op_describe({"docId": doc_id})


def test_capabilities_include_describe(bridge):
    reply = bridge.op_capabilities({})
    assert "describe" in reply["capabilities"]
    assert "open" in reply["capabilities"]


# ------------------------------------------------------------------- the loop
def _lines(*requests: dict) -> io.StringIO:
    return io.StringIO("".join(json.dumps(request) + "\n" for request in requests))


def _replies(sink: io.StringIO) -> list[dict]:
    sink.seek(0)
    return [json.loads(line) for line in sink if line.strip()]


def test_serve_speaks_one_json_object_per_line(sample_copy):
    path = str(sample_copy("welcome.pdf"))
    requests = _lines(
        {"id": 1, "method": "capabilities", "params": {}},
        {"id": 2, "method": "open", "params": {"path": path}},
        {"id": 3, "method": "rotatePages", "params": {"docId": "doc-1", "pages": [0], "delta": 90}},
        {"id": 4, "method": "describe", "params": {"docId": "doc-1"}},
        {"id": 5, "method": "close", "params": {"docId": "doc-1"}},
    )
    sink = io.StringIO()

    assert serve(requests, sink) == 0

    replies = _replies(sink)
    assert [reply["id"] for reply in replies] == [1, 2, 3, 4, 5]
    assert all(reply["ok"] for reply in replies)
    opened = replies[1]["result"]
    assert opened["docId"] == "doc-1"
    assert replies[2]["result"] == {"pageCount": 5}
    # The rotation travelled over the wire, so the description must show it.
    # JSON turns the engine's tuples into lists on the way out.
    described = replies[3]["result"]
    assert list(described["pageSizes"][0]) == list(reversed(opened["pageSizes"][0]))
    assert replies[4]["result"] == {"closed": True}


def test_serve_describes_the_live_document_over_the_wire(sample_copy):
    path = str(sample_copy("welcome.pdf"))
    requests = _lines(
        {"id": 1, "method": "open", "params": {"path": path}},
        {"id": 2, "method": "addMarkup", "params": {"docId": "doc-1", "page": 0, "kind": "highlight", "quads": [[10.0, 10.0, 210.0, 30.0]], "content": "over the wire"}},
        {"id": 3, "method": "describe", "params": {"docId": "doc-1"}},
    )
    sink = io.StringIO()

    serve(requests, sink)

    replies = _replies(sink)
    described = replies[-1]["result"]
    assert replies[0]["result"]["pages"][0]["annotations"] == []
    assert len(described["pages"][0]["annotations"]) == 1
    assert described["pages"][0]["annotations"][0]["content"] == "over the wire"


def test_serve_reports_errors_as_ordinary_replies(sample_copy):
    path = str(sample_copy("welcome.pdf"))
    requests = _lines(
        {"id": 1, "method": "nonsense", "params": {}},
        {"id": 2, "method": "open", "params": {"path": path}},
        {"id": 3, "method": "describe", "params": {"docId": "doc-9"}},
        {"id": 4, "method": "open", "params": {}},
    )
    sink = io.StringIO()

    serve(requests, sink)

    replies = _replies(sink)
    assert replies[0]["ok"] is False and "Unknown method" in replies[0]["error"]
    assert replies[1]["ok"] is True
    assert replies[2]["ok"] is False and "Unknown document id" in replies[2]["error"]
    assert replies[3]["ok"] is False and "A path is required" in replies[3]["error"]


def test_serve_survives_a_malformed_line():
    sink = io.StringIO()
    assert serve(io.StringIO("this is not json\n"), sink) == 0
    replies = _replies(sink)
    assert replies[0]["ok"] is False
    assert "Malformed request" in replies[0]["error"]


def test_serve_ignores_notifications(sample_copy):
    """A request without an id is a notification and never gets a reply."""
    path = str(sample_copy("welcome.pdf"))
    requests = _lines(
        {"method": "open", "params": {"path": path}},
        {"id": 7, "method": "open", "params": {"path": path}},
    )
    sink = io.StringIO()

    serve(requests, sink)

    replies = _replies(sink)
    assert [reply["id"] for reply in replies] == [7]


def test_serve_closes_every_document_before_exiting(monkeypatch, sample_copy):
    """stdout closing means the client is gone: no file handle may survive."""
    instances: list = []
    real_bridge = bridge_module.Bridge

    class Spy(real_bridge):  # type: ignore[misc, valid-type]
        # The loop builds its own bridge, so the class itself is the seam that
        # lets this test reach the documents it opened.
        def __init__(self) -> None:
            super().__init__()
            instances.append(self)

    monkeypatch.setattr(bridge_module, "Bridge", Spy)
    path = str(sample_copy("welcome.pdf"))
    requests = _lines({"id": 1, "method": "open", "params": {"path": path}})

    assert serve(requests, io.StringIO()) == 0

    assert len(instances) == 1
    documents = list(instances[0]._documents.values())  # noqa: SLF001 - lifecycle check
    assert documents, "the loop must have opened the document it was asked for"
    for document in documents:
        with pytest.raises(ValueError, match="closed"):
            document.page_count


# ------------------------------------------------------------- the entry point
def test_the_application_can_serve_the_bridge_instead_of_the_gui(capsys, monkeypatch):
    """The shipped binary exposes the protocol through ``--bridge``.

    docs/BRIDGE.md promises a client it can spawn the published application and
    speak the protocol, so the flag has to reach the loop before any window, Qt
    application object, or settings file is involved.
    """
    from pdf_studio.main import _parse_args, main

    assert _parse_args(["--bridge"]).bridge is True
    assert _parse_args([]).bridge is False
    assert _parse_args(["a.pdf"]).bridge is False

    requests = _lines({"id": 1, "method": "ping", "params": {}})
    monkeypatch.setattr(sys, "stdin", requests)

    assert main(["--bridge"]) == 0

    replies = _replies(io.StringIO(capsys.readouterr().out))
    assert len(replies) == 1
    assert replies[0]["id"] == 1
    assert replies[0]["ok"] is True
    assert replies[0]["result"]["pong"] is True