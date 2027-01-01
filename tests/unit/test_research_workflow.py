"""The research coordinator is a read-only, scope-bound projection of the web receipt."""

import copy
import json

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.server import _build_offline_server
from tests.unit.test_project_workspace import BASE, CAPS, build

NAME = "plan_project_research"
URL = BASE + "/agent/workflow"
NEEDED = {*CAPS, "research_agent", "research_workflow"}
KEYS = ["1" * 64, "2" * 64]
ARGS = dict(project_id="project1", revision=3, project_revision=5, goal="private-goal")
DEFAULT = dict(
    revision=3,
    project_revision=5,
    goal="private-goal",
    source_keys=[],
    sources=[],
    semantic=False,
    use_experiment=False,
    benchmark_id=None,
    direction="",
    minimum_gain="",
    repetitions=3,
)
REVIEW = {"kind": "review", "id": "review1"}
EVIDENCE = [
    dict(
        **REVIEW,
        key=key,
        saved=True,
        title="private-title",
        text="private-quote",
        page=2,
        type="table_cell",
        table="private-table",
        row="private-row-" + key[0],
        column="private-metric",
        verification="verified",
        private_metadata="not-for-the-tool",
    )
    for key in KEYS
]
READY = dict(
    protocol="research-workflow-v1",
    receipt_id="f" * 64,
    revision=3,
    project_revision=5,
    status="ready",
    summary="private-summary",
    steps=[
        dict(tool=tool, status="done", message="private-message")
        for tool in ["scope", "compare", "design", "decide"]
    ],
    blockers=[],
    next=dict(tool="review", label="private-label", reason="private-reason"),
    action="propose",
    evidence=EVIDENCE,
    search_info=None,
    external_calls=0,
    comparison=dict(
        status="conditional",
        reason="",
        baseline="50%",
        candidate="51.1%",
        metric="private-metric",
        unit="%",
        delta="+1.1%p",
        relative="+2.2%",
    ),
    design=dict(
        hypothesis="private-claim",
        controls="private-conditions",
        success_criteria="private-criteria",
        risk="private-risk",
        falsifier="private-refutation",
        repetitions=3,
    ),
    measurement=None,
    verification=None,
    debug="not-for-the-tool",
)
MEASURE = dict(
    status="met",
    completed=2,
    planned=2,
    baseline_mean="private-value",
    candidate_mean="private-result",
    delta="private-delta",
    improved=2,
    declined=0,
    tied=0,
    reason="private-explanation",
)
VERIFY = dict(
    benchmark_id="run1",
    status="entailed",
    lean_status="verified",
    lean_version="4.37.1",
    criteria=[dict(symbol=x, label="private-rule", met=True) for x in "ABCDE"],
)


async def test_registration_requires_project_workflow_and_explicit_scope():
    for server in (_build_offline_server(), *(build(NEEDED - {item}) for item in NEEDED)):
        assert NAME not in {tool.name for tool in await server.list_tools()}
    inventory = {t.name: t for t in await build(NEEDED).list_tools()}
    tool = inventory[NAME]
    assert tool.annotations.readOnlyHint is True and tool.annotations.openWorldHint is False
    assert tool.inputSchema["additionalProperties"] is False
    assert set(tool.inputSchema["required"]) == set(ARGS)
    assert all("advance" not in name for name in inventory)


@respx.mock
async def test_summary_is_metadata_only_and_full_is_explicit():
    route = respx.post(URL).respond(json=READY)
    args = {**ARGS, "source_keys": KEYS}
    mcp = build(NEEDED)
    summary = (await mcp.call_tool(NAME, args))[1]
    assert route.call_count == 1
    assert json.loads(route.calls.last.request.content) == {**DEFAULT, "source_keys": KEYS}
    assert route.calls.last.request.extensions["timeout"]["read"] >= 90
    assert "private-" not in json.dumps(summary)
    assert summary["action"] == "propose"
    assert summary["evidence"] == [dict(**REVIEW, key=k, saved=True, page=2) for k in KEYS]
    assert summary["next"] == {"tool": "review"}
    detail = (await mcp.call_tool(NAME, {**args, "include_details": True}))[1]
    assert route.call_count == 2
    assert detail["design"]["hypothesis"] == "private-claim"
    assert detail["evidence"][0]["text"] == "private-quote"
    assert "not-for-the-tool" not in json.dumps(detail)
    assert "include_details" not in json.loads(route.calls.last.request.content)


@respx.mock
async def test_hold_with_no_sources_and_optional_checks():
    check = {
        **READY,
        "status": "blocked",
        "action": "none",
        "evidence": [],
        "comparison": None,
        "design": None,
        "steps": [
            dict(tool="scope", status="held", message="private-hold"),
            dict(tool="decide", status="held", message="private-outcome"),
        ],
        "blockers": ["private-blocker"],
        "next": dict(tool="sources", label="private-next", reason="private-reason"),
    }
    route = respx.post(URL).respond(json=check)
    mcp = build(NEEDED)
    blocked = (await mcp.call_tool(NAME, ARGS))[1]
    assert blocked["status"] == "blocked" and "private-" not in json.dumps(blocked)
    route.respond(
        json={
            **READY,
            "action": "none",
            "status": "review",
            "design": None,
            "measurement": MEASURE,
            "verification": VERIFY,
            "steps": READY["steps"][:2]
            + [
                dict(tool=t, status="done", message="private")
                for t in ["measure", "verify", "decide"]
            ],
        }
    )
    args = {**ARGS, "source_keys": KEYS, "benchmark_id": "run1", "use_experiment": True}
    result = (await mcp.call_tool(NAME, args))[1]
    assert result["measurement"]["status"] == "met"
    assert result["verification"]["lean_status"] == "verified"
    assert "private-" not in json.dumps(result)
    detail = (await mcp.call_tool(NAME, {**args, "include_details": True}))[1]
    assert detail["verification"] == VERIFY and detail["measurement"] == MEASURE


@respx.mock
async def test_pin_is_only_a_recommendation_and_never_sends_a_mutation():
    info = dict(mode="terms", reason="unavailable", candidate_count=12)
    found = [{**e, "saved": False} for e in EVIDENCE]
    route = respx.post(URL).respond(
        json={
            **READY,
            "evidence": found,
            "action": "pin",
            "status": "review",
            "search_info": info,
            "next": dict(tool="notes", label="private", reason="private"),
            "steps": [
                READY["steps"][0],
                dict(tool="retrieve", status="done", message="private"),
                *READY["steps"][1:],
            ],
        }
    )
    result = (await build(NEEDED).call_tool(NAME, {**ARGS, "sources": [REVIEW], "semantic": True}))[
        1
    ]
    assert result["action"] == "pin" and result["search_info"] == info
    assert len(respx.calls) == route.call_count == 1


@pytest.mark.parametrize(
    "patch",
    [
        {"source_keys": KEYS * 2},
        {"source_keys": ["a"]},
        {"source_keys": [str(n) * 64 for n in range(7)]},
        {"sources": [REVIEW, REVIEW]},
        {"sources": [{"kind": "review", "id": str(i)} for i in range(5)]},
        {"sources": [{**REVIEW, "raw": "private"}]},
        {"semantic": True},
        {"revision": True},
        {"project_revision": 0},
        {"repetitions": 31},
        {"repetitions": True},
        {"direction": "increase"},
        {"goal": "  "},
        {"benchmark_id": "../bad"},
        {"include_details": 1},
        {"external": True},
        {"use_experiment": 1},
        {"confirm": True},
        {"minimum_gain": "1e-3"},
        {"project_id": "../private"},
    ],
)
@respx.mock
async def test_invalid_input_never_sends_a_request(patch):
    with pytest.raises(ToolError):
        await build(NEEDED).call_tool(NAME, {**ARGS, **patch})
    assert not respx.calls


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(protocol="other"),
        lambda r: r.update(revision=2),
        lambda r: r.update(project_revision=4),
        lambda r: r.update(receipt_id="bad"),
        lambda r: r.update(external_calls=1),
        lambda r: r.update(external_calls=False),
        lambda r: r.update(status="blocked"),
        lambda r: r.update(action="pin"),
        lambda r: r.update(action="approve"),
        lambda r: r.update(action="none"),
        lambda r: r["comparison"].update(delta="+1%"),
        lambda r: r["comparison"].update(relative="+0.1%"),
        lambda r: r["comparison"].update(metric="unrelated"),
        lambda r: r["evidence"][1].update(page=3),
        lambda r: r["evidence"][0].update(verification="unverified"),
        lambda r: r["next"].update(tool="sources"),
        lambda r: r["steps"].pop(1),
        lambda r: r.update(steps=[]),
        lambda r: r["steps"].append(r["steps"][0]),
        lambda r: r.update(verification=VERIFY),
        lambda r: r.update(measurement=MEASURE),
        lambda r: r.update(evidence=r["evidence"][::-1]),
        lambda r: r["evidence"][0].update(saved=False),
        lambda r: r["evidence"][0].update(key="e" * 64),
        lambda r: r["evidence"][1].update(key=KEYS[0]),
        lambda r: r["comparison"].update(status="hold"),
        lambda r: r["design"].update(repetitions=2),
        lambda r: r["next"].update(tool="approve"),
        lambda r: r.update(design=None),
    ],
)
@respx.mock
async def test_rejects_unbound_or_unsafe_receipts_without_echoing_text(mutate):
    row = copy.deepcopy(READY)
    mutate(row)
    respx.post(URL).respond(json=row)
    with pytest.raises(ToolError) as exc:
        await build(NEEDED).call_tool(NAME, {**ARGS, "source_keys": KEYS, "include_details": True})
    assert "private" not in str(exc.value)


@respx.mock
async def test_remote_error_does_not_echo_private_details():
    respx.post(URL).respond(409, json={"detail": "private document changed"})
    with pytest.raises(ToolError) as exc:
        await build(NEEDED).call_tool(NAME, ARGS)
    assert "private" not in str(exc.value)


@pytest.mark.parametrize(
    "what", ["incomplete", "unbound", "wrong_truth", "duplicate_symbol", "wrong_delta"]
)
@respx.mock
async def test_checked_inputs_are_bound_to_returned_counts_and_proof(what):
    row = {
        **copy.deepcopy(READY),
        "status": "review",
        "action": "none",
        "design": None,
        "measurement": copy.deepcopy(MEASURE),
        "verification": copy.deepcopy(VERIFY),
        "steps": [
            dict(tool=t, status="done", message="private")
            for t in ["scope", "compare", "measure", "verify", "decide"]
        ],
    }
    if what == "incomplete":
        row["measurement"]["planned"] = 3
    if what == "unbound":
        row["verification"]["benchmark_id"] = "different"
    if what == "wrong_truth":
        row["verification"]["criteria"][0]["met"] = False
    if what == "duplicate_symbol":
        row["verification"]["criteria"][1]["symbol"] = "A"
    if what == "wrong_delta":
        row["measurement"]["improved"] = 3
    respx.post(URL).respond(json=row)
    with pytest.raises(ToolError) as exc:
        await build(NEEDED).call_tool(
            NAME, {**ARGS, "source_keys": KEYS, "use_experiment": True, "benchmark_id": "run1"}
        )
    assert "private" not in str(exc.value)


@respx.mock
async def test_mixed_scope_can_find_a_better_matched_pair_inside_selected_review():
    info = dict(mode="terms", reason="ok", candidate_count=4)
    found = [{**e, "saved": False} for e in EVIDENCE]
    respx.post(URL).respond(
        json={
            **READY,
            "evidence": found,
            "action": "pin",
            "status": "review",
            "search_info": info,
            "next": dict(tool="notes", label="private", reason="private"),
            "steps": [
                READY["steps"][0],
                dict(tool="retrieve", status="done", message="private"),
                *READY["steps"][1:],
            ],
        }
    )
    args = {**ARGS, "source_keys": ["c" * 64, "d" * 64], "sources": [REVIEW]}
    out = (await build(NEEDED).call_tool(NAME, args))[1]
    assert out["action"] == "pin" and out["search_info"] == info
