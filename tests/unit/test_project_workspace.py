"""Exercise real FastMCP validation and private project requests without a live account."""

import copy
import json

import pytest
import respx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.capability import ServerCapabilities
from jiphyeonjeon_mcp.client import JiphyeonjeonClient
from jiphyeonjeon_mcp.server import _build_offline_server
from jiphyeonjeon_mcp.tools import register_all
from tests.unit.test_tools import _settings

BASE = "http://backend.test/api/me/research-projects/project1/workspace"
READ = "get_project_workspace"
ASK = "query_project_evidence"
SAVE = "save_project_evidence"
CAPS = {"research_projects", "project_evidence"}
SOURCE = {"kind": "document", "id": "pdf1"}
REF = {**SOURCE, "key": "a" * 64}
PASSAGE = {"key": REF["key"], "text": "untrusted excerpt", "type": "document", "page": 2}
CARD = {**REF, "note": "private note", "title": "article", "passage": PASSAGE}
DOC = {"id": "pdf1", "title": "article", "available": True}
DECISION = {"text": "private choice", "status": "deferred", "evidence": [REF]}
PLAN = {"hypothesis": "private hypothesis", "baseline": "B", "controls": "", "success_criteria": ""}
STATE = {
    "revision": 3,
    "documents": [DOC],
    "cards": [CARD],
    **PLAN,
    "decisions": [{**DECISION, "created_at": "2027-01-01T00:00:00Z", "plan": PLAN}],
}
EMPTY = {"revision": 0, "documents": [], "cards": [], "decisions": [], **dict.fromkeys(PLAN, "")}
SAVE_ARGS = {"project_id": "project1", "revision": 3, "confirm": True}
QUESTION = {"question": "What evidence?", "sources": [SOURCE]}
SOURCED = {**SOURCE, "title": "article", "status": "ready", "passages": [PASSAGE]}


def build(caps=CAPS):
    mcp = FastMCP(name="workspace")

    async def factory():
        return JiphyeonjeonClient(_settings())

    register_all(mcp, factory, ServerCapabilities(version="1.1", capabilities=frozenset(caps)))
    return mcp


async def test_registration_requires_both_capabilities():
    for legacy in (
        build({"research_projects"}),
        build({"project_evidence"}),
        _build_offline_server(),
    ):
        assert {t.name for t in await legacy.list_tools()}.isdisjoint({READ, ASK, SAVE})
    tools = {t.name: t for t in await build().list_tools()}
    for name in (READ, ASK, SAVE):
        assert tools[name].inputSchema["additionalProperties"] is False
        assert tools[name].annotations.readOnlyHint is (name != SAVE)


@respx.mock
async def test_metadata_only_by_default_including_missing_and_expired_material():
    mcp = build()
    get = respx.get(BASE).respond(json=STATE)
    summary = (await mcp.call_tool(READ, {"project_id": "project1"}))[1]
    assert summary["cards"] == [{**REF, "title": "article", "available": True}]
    assert summary["plan_fields"] == ["hypothesis", "baseline"]
    assert "untrusted excerpt" not in json.dumps(summary)
    assert "private" not in json.dumps(summary)
    detail = (await mcp.call_tool(READ, {"project_id": "project1", "include_excerpts": True}))[1]
    assert detail == STATE
    get.respond(json={**STATE, "cards": [{**CARD, "passage": None}]})
    assert (await mcp.call_tool(READ, {"project_id": "project1"}))[1]["cards"][0][
        "available"
    ] is False


@respx.mock
async def test_retrieve_only_requested_sources_in_order():
    mcp = build()
    other = {"kind": "review", "id": "review1"}
    request = {**QUESTION, "sources": [SOURCE, other]}
    missing = {**other, "status": "unavailable", "title": "", "passages": []}
    response = {**request, "sources": [SOURCED, missing]}
    route = respx.post(BASE + "/query").respond(json=response)
    result = (await mcp.call_tool(ASK, {"project_id": "project1", **request}))[1]
    assert result == response
    assert json.loads(route.calls.last.request.content) == request
    for bad in [[SOURCED], [missing, SOURCED], [{**SOURCED, "status": "empty"}, missing]]:
        route.respond(json={**response, "sources": bad})
        with pytest.raises(ToolError):
            await mcp.call_tool(ASK, {"project_id": "project1", **request})


@respx.mock
@pytest.mark.parametrize(
    "name, args",
    [
        (READ, {"project_id": "../no"}),
        (READ, {"include_excerpts": "false"}),
        (ASK, {**QUESTION, "sources": []}),
        (ASK, {**QUESTION, "sources": [SOURCE, SOURCE]}),
        (ASK, {**QUESTION, "sources": [{**SOURCE, "id": str(i)} for i in range(5)]}),
        (ASK, {**QUESTION, "sources": [{**SOURCE, "title": "not a coordinate"}]}),
        (SAVE, {**SAVE_ARGS, "confirm": False, "decision": DECISION}),
        (SAVE, {**SAVE_ARGS, "confirm": 1, "decision": DECISION}),
        (SAVE, {**SAVE_ARGS, "revision": True, "decision": DECISION}),
        (SAVE, {**SAVE_ARGS, "cards": [CARD]}),
        (SAVE, {**SAVE_ARGS, "cards": [{**REF, "key": "fake"}]}),
        (SAVE, {**SAVE_ARGS, "decision": {**DECISION, "evidence": [CARD]}}),
    ],
)
async def test_rejected_before_network(name, args):
    with pytest.raises(ToolError):
        await build().call_tool(name, {"project_id": "project1", **args})
    assert not respx.calls


@respx.mock
async def test_preserve_cards_and_documents_on_revised_plan_and_append_only_decision():
    mcp = build()
    respx.get(BASE).respond(json=STATE)
    new_ref = {"kind": "document", "id": "pdf2", "key": "b" * 64}
    add = {**new_ref, "note": "new note"}
    decision = {"status": "proposed", "text": "try x", "evidence": [REF, new_ref]}
    reply = {
        **STATE,
        "revision": 4,
        "baseline": "C",
        "documents": [DOC, {**DOC, "id": "pdf2"}],
        "cards": [
            CARD,
            {**add, "title": "new title", "passage": {**PASSAGE, "key": new_ref["key"]}},
        ],
        "decisions": [
            *STATE["decisions"],
            {**decision, "created_at": "2027-02-01", "plan": {**PLAN, "baseline": "C"}},
        ],
    }
    put = respx.put(BASE + "?revision=3").respond(json=reply)
    result = (
        await mcp.call_tool(
            SAVE, {**SAVE_ARGS, "cards": [add], "baseline": "C", "decision": decision}
        )
    )[1]
    assert result == {"project_id": "project1", "revision": 4, "card_count": 2, "decision_count": 2}
    assert json.loads(put.calls.last.request.content) == {
        **PLAN,
        "baseline": "C",
        "cards": [{**REF, "note": "private note"}, add],
        "document_ids": ["pdf1", "pdf2"],
        "decision": decision,
    }
    assert b"untrusted excerpt" not in put.calls.last.request.content


@respx.mock
async def test_new_workspace_and_conflict_never_retry():
    respx.get(BASE).respond(json=EMPTY)
    put = respx.put(BASE + "?revision=0").respond(json={**EMPTY, "revision": 1, "hypothesis": "H"})
    args = {**SAVE_ARGS, "revision": 0, "hypothesis": "H"}
    mcp = build()
    assert (await mcp.call_tool(SAVE, args))[1]["revision"] == 1
    put.respond(status_code=409, json={"detail": "conflict"})
    with pytest.raises(ToolError):
        await mcp.call_tool(SAVE, args)
    assert put.call_count == 2


@respx.mock
async def test_malformed_revisions_missing_cards_and_duplicate_references_never_write():
    mcp = build()
    route = respx.get(BASE)
    for state, changes in [
        ({**STATE, "revision": 1}, {"baseline": "changed"}),
        ({**STATE, "cards": [CARD, CARD]}, {"baseline": "changed"}),
        ({**STATE, "documents": None}, {"baseline": "changed"}),
        (
            {**STATE, "cards": [{**CARD, "passage": {**PASSAGE, "key": "b" * 64}}]},
            {"baseline": "changed"},
        ),
        (STATE, {"cards": [REF]}),
        (STATE, {"document_ids": ["pdf1"]}),
        (STATE, {"decision": {**DECISION, "evidence": [{**REF, "key": "f" * 64}]}}),
        (STATE, {"cards": [{**REF, "id": str(i)} for i in range(40)]}),
    ]:
        route.respond(json=state)
        with pytest.raises(ToolError):
            await mcp.call_tool(SAVE, {**SAVE_ARGS, **changes})
    assert all(c.request.method == "GET" for c in respx.calls)


@respx.mock
async def test_write_receipt_must_preserve_existing_content_and_match_new_revision():
    respx.get(BASE).respond(json=STATE)
    put = respx.put(BASE + "?revision=3")
    mcp = build()
    expected = {**STATE, "revision": 4, "baseline": "new"}
    for change in (
        {"revision": 3},
        {"cards": []},
        {"decisions": []},
        {"baseline": "wrong"},
        {"documents": []},
    ):
        put.respond(json=copy.deepcopy({**expected, **change}))
        with pytest.raises(ToolError):
            await mcp.call_tool(SAVE, {**SAVE_ARGS, "baseline": "new"})


@respx.mock
async def test_removed_source_may_be_preserved_but_never_accepted_as_newly_verified():
    missing = {**CARD, "passage": None, "title": ""}
    existing = {**STATE, "cards": [missing], "documents": [{**DOC, "available": False}]}
    get = respx.get(BASE).respond(json=existing)
    put = respx.put(BASE + "?revision=3").respond(
        json={**existing, "revision": 4, "baseline": "updated"}
    )
    mcp = build()
    assert (await mcp.call_tool(SAVE, {**SAVE_ARGS, "baseline": "updated"}))[1]["revision"] == 4
    get.respond(json={**STATE, "cards": []})
    put.respond(json={**STATE, "revision": 4, "cards": [missing]})
    with pytest.raises(ToolError):
        await mcp.call_tool(SAVE, {**SAVE_ARGS, "cards": [{**REF, "note": CARD["note"]}]})


@respx.mock
async def test_bad_private_payload_shape_is_not_copied_into_an_error():
    respx.get(BASE).respond(json={**STATE, "cards": [{**CARD, "passage": {"text": "secret"}}]})
    with pytest.raises(ToolError) as exc:
        await build().call_tool(READ, {"project_id": "project1"})
    assert "secret" not in str(exc.value)


EXPERIMENT = {
    "candidate": "prototype-alpha",
    "metric": "first token latency",
    "unit": "ms",
    "direction": "lower",
    "minimum_gain": "8.002",
    "repetitions": 2,
    "runs": [{"baseline": "124.567", "candidate": "110.020"}],
    "source_keys": [],
}


@respx.mock
async def test_experiment_inputs_and_history_are_strictly_opt_in():
    mcp = build()
    old = {**STATE["decisions"][0], "experiment": {**EXPERIMENT, "candidate": "earlier"}}
    workspace = {**STATE, "experiment": EXPERIMENT, "decisions": [old]}
    route = respx.get(BASE).respond(json=workspace)
    summary = (await mcp.call_tool(READ, {"project_id": "project1"}))[1]
    assert "experiment" not in summary and "experiment" not in summary["decisions"][0]
    for value in ("earlier", "prototype-alpha", "124.567", "first token latency"):
        assert value not in json.dumps(summary)
    detail = (await mcp.call_tool(READ, {"project_id": "project1", "include_excerpts": True}))[1]
    assert detail == workspace
    route.respond(json={**workspace, "experiment": {**EXPERIMENT, "repetitions": True}})
    with pytest.raises(ToolError) as error:
        await mcp.call_tool(READ, {"project_id": "project1"})
    assert "prototype-alpha" not in str(error.value)


@respx.mock
async def test_workspace_edits_preserve_plan_and_historical_run_inputs_without_replaying_them():
    old = {**STATE["decisions"][0], "experiment": {**EXPERIMENT, "candidate": "earlier"}}
    workspace = {**STATE, "experiment": EXPERIMENT, "decisions": [old]}
    respx.get(BASE).respond(json=workspace)
    expected = {**workspace, "revision": 4, "baseline": "revised"}
    put = respx.put(BASE + "?revision=3").respond(json=expected)
    mcp = build()
    args = {**SAVE_ARGS, "baseline": "revised"}
    result = (await mcp.call_tool(SAVE, args))[1]
    assert result["revision"] == 4 and "experiment" not in result
    body = json.loads(put.calls.last.request.content)
    assert "experiment" not in body and "decisions" not in body
    assert "prototype-alpha" not in json.dumps(body)
    for change in [
        {"experiment": None},
        {"experiment": {**EXPERIMENT, "runs": []}},
        {"decisions": [{**old, "experiment": EXPERIMENT}]},
    ]:
        put.respond(json={**expected, **change})
        with pytest.raises(ToolError):
            await mcp.call_tool(SAVE, args)


@respx.mock
@pytest.mark.parametrize("mode", ["manual", "bound", "unrelated"])
async def test_new_decision_checks_the_matching_experiment_snapshot(mode):
    second = {**REF, "key": "b" * 64}
    card = {**second, "title": "two", "note": "", "passage": {**PASSAGE, "key": second["key"]}}
    design = {**EXPERIMENT, "source_keys": [] if mode == "manual" else [REF["key"], second["key"]]}
    workspace = {**STATE, "experiment": design, "cards": [CARD, card]}
    respx.get(BASE).respond(json=workspace)
    decision = {**DECISION, "evidence": [REF, second] if mode == "bound" else [REF]}
    record = {**decision, "created_at": "2027-01-01T04:00:00Z", "plan": PLAN}
    snapshot = {} if mode == "unrelated" else {"experiment": design}
    reply = {**workspace, "revision": 4, "decisions": [*STATE["decisions"], {**record, **snapshot}]}
    put = respx.put(BASE + "?revision=3").respond(json=reply)
    mcp = build()
    args = {**SAVE_ARGS, "decision": decision}
    assert (await mcp.call_tool(SAVE, args))[1]["decision_count"] == 2
    assert b'"experiment":' not in put.calls.last.request.content
    wrong = {} if mode != "unrelated" else {"experiment": design}
    put.respond(json={**reply, "decisions": [*STATE["decisions"], {**record, **wrong}]})
    with pytest.raises(ToolError):
        await mcp.call_tool(SAVE, args)
