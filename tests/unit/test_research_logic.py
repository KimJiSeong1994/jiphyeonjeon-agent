"""Read-only argument checks. Only constrained logical input travels over the wire."""

import copy
import hashlib
import json

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.server import _build_offline_server
from jiphyeonjeon_mcp.tools.research_logic import _mask
from tests.unit.test_project_workspace import BASE, CAPS, build
from tests.unit.test_research_runs import VALIDATION

NAME = "check_project_argument"
NEEDED = {*CAPS, "research_agent", "research_logic"}
URL = BASE + "/agent/logic/check"
ARGS = {
    "project_id": "project1",
    "revision": 3,
    "title": "private proof",
    "labels": {"A": "first", "B": "second"},
    "premises": ["A", "A -> B"],
    "conclusion": "B",
}
BODY = {**{k: v for k, v in ARGS.items() if k != "project_id"}, "benchmark_id": None}
SOURCE = "synthetic private proof receipt"
RECEIPT = {
    **BODY,
    "facts": [],
    "variables": ["A", "B"],
    "status": "entailed",
    "witness": {"A": True, "B": True},
    "counterexample": None,
    "used_premises": [1, 2],
    "lean_status": "verified",
    "lean_version": "4.37.1",
    "check_id": "a" * 64,
    "warnings": [],
    "source": SOURCE,
    "source_sha256": hashlib.sha256(SOURCE.encode()).hexdigest(),
}


async def test_negotiation_follows_agent_not_paid_execution_or_offline():
    for server in (_build_offline_server(), *(build(NEEDED - {k}) for k in NEEDED)):
        assert NAME not in {t.name for t in await server.list_tools()}
    for caps in (NEEDED, {*VALIDATION, "research_logic"}):
        tools = {t.name: t for t in await build(caps).list_tools()}
        assert tools[NAME].annotations.readOnlyHint is True
        schema = tools[NAME].inputSchema
        assert schema["additionalProperties"] is False
        assert set(schema["properties"]) == set(ARGS) | {"benchmark_id"}


@respx.mock
@pytest.mark.parametrize(
    ("status", "version"),
    [("verified", "4.37.1"), ("unavailable", None), ("error", None), ("error", "4.37.1")],
)
async def test_preserves_actual_kernel_status_but_does_not_send_or_return_source(status, version):
    answer = {**RECEIPT, "lean_status": status, "lean_version": version}
    route = respx.post(URL).respond(json=answer)
    result = (await build(NEEDED).call_tool(NAME, ARGS))[1]
    assert route.call_count == len(respx.calls) == 1
    assert json.loads(route.calls.last.request.content) == BODY
    assert result == {k: v for k, v in answer.items() if k != "source"}
    assert SOURCE not in json.dumps(result)


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"source": "private"},
        {"action": "record"},
        {"lean": "#eval private"},
        {"labels": {"G": "private"}},
        {"labels": {"A": " "}},
        {"labels": {"A": "first"}},
        {"revision": True},
        {"premises": ["A"] * 9},
        {"premises": ["A ->"]},
        {"conclusion": "G"},
        {"conclusion": "A B"},
        {"conclusion": "B\n#eval private"},
        {"conclusion": "B; private"},
        {"conclusion": "B " * 61},
        {"conclusion": "!" * 17 + "A"},
        {"conclusion": "A & | B"},
        {"conclusion": "B)"},
        {"benchmark_id": "bench-1"},
        {"benchmark_id": "private/argument", "labels": {}},
    ],
)
async def test_unsupported_syntax_or_attempted_write_never_reaches_http(patch):
    with pytest.raises(ToolError) as exc:
        await build(NEEDED).call_tool(NAME, {**ARGS, **patch})
    assert "private" not in str(exc.value)
    assert not respx.calls


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"title": "private swapped"},
        {"revision": 4},
        {"revision": True},
        {"conclusion": "!B"},
        {"labels": {"A": "private", "B": "second"}},
        {"premises": ["A", "B"]},
        {"status": "refuted"},
        {"variables": ["A"]},
        {"witness": {"A": True, "B": False}},
        {"witness": None},
        {"witness": {"A": True, "B": 1}},
        {"counterexample": {"A": False, "B": False}},
        {"used_premises": [1]},
        {"used_premises": [0, 1]},
        {"source_sha256": "b" * 64},
        {"lean_version": None},
        {"lean_status": "unavailable"},
        {"facts": [{"symbol": "A", "left": "1", "right": "1", "op": "ge"}]},
        {"extra": "private"},
        {"check_id": "private"},
    ],
)
async def test_inconsistent_receipt_is_not_forwarded_or_retried(patch):
    respx.post(URL).respond(json={**RECEIPT, **patch})
    with pytest.raises(ToolError) as exc:
        await build(NEEDED).call_tool(NAME, ARGS)
    assert "private" not in str(exc.value)
    assert len(respx.calls) == 1


@respx.mock
@pytest.mark.parametrize("symbols", ["ABCD", "ABCDE"])
async def test_bound_measurement_accepts_only_original_symbols_and_exact_numeric_properties(
    symbols,
):
    args = {
        **ARGS,
        "labels": {"F": "private claim"},
        "benchmark_id": "bench-1",
        "premises": [],
        "conclusion": "F",
    }
    facts = [
        {"symbol": s, "left": str(10**38 + 1), "op": "gt", "right": str(10**38)} for s in symbols
    ]
    fixed = dict.fromkeys(symbols, True)
    answer = {
        **RECEIPT,
        "labels": dict.fromkeys(symbols, "server claim") | args["labels"],
        "facts": facts,
        "premises": [],
        "conclusion": "F",
        "variables": list(symbols + "F"),
        "benchmark_id": "bench-1",
        "used_premises": [],
        "status": "undetermined",
        "witness": {**fixed, "F": True},
        "counterexample": {**fixed, "F": False},
    }
    route = respx.post(URL).respond(json=answer)
    server = build(NEEDED)
    result = (await server.call_tool(NAME, args))[1]
    assert result["facts"] == facts and result["witness"]["F"] and not result["counterexample"]["F"]
    assert json.loads(route.calls.last.request.content)["labels"] == args["labels"]
    broken = copy.deepcopy(answer)
    broken["facts"][0]["left"] = str(10**38)
    route.respond(json=broken)
    with pytest.raises(ToolError):
        await server.call_tool(NAME, args)


@pytest.mark.parametrize(
    ("expression", "equivalent"),
    [
        ("A -> B -> C", "!A | !B | C"),
        ("A & B | C", "(A & B) | C"),
        ("!(A | B)", "!A & !B"),
        ("A -> B & C", "!A | (B & C)"),
        ("A | B & C", "A | (B & C)"),
        ("!!A", "A"),
    ],
)
def test_truth_table_operator_precedence(expression, equivalent):
    assert _mask(expression) == _mask(equivalent)
