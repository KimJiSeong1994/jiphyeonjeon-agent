"""Project proposal API and private MCP request / response boundaries."""

import copy
import json

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.server import _build_offline_server
from tests.unit.test_project_workspace import BASE, CAPS, EXPERIMENT, PLAN, SAVE_ARGS, build

READ = "get_project_proposals"
PROPOSE = "propose_project_experiment"
BOTH = {READ, PROPOSE}
AGENT = {*CAPS, "research_agent"}
URL = BASE + "/agent"
PROJECT = {"project_id": "project1"}
KEYS = ["a" * 64, "b" * 64]
ARGS = {**SAVE_ARGS, "goal": "private objective", "source_keys": KEYS}
DRAFT = {
    "id": "review-1",
    "kind": "review",
    "status": "pending",
    "revision": 3,
    "created_at": "2027-01-01T12:00:00+00:00",
    "details": {
        "goal": ARGS["goal"],
        "source_keys": KEYS,
        "can_apply": True,
        "advice": {
            "mode": "rules",
            "risk": "private",
            "citations": [1, 2],
            "falsifier": "fail",
            "next_step": "check",
        },
        "plan": {
            **PLAN,
            "experiment": {
                **EXPERIMENT,
                "source_keys": KEYS,
                "runs": [],
                "direction": "",
                "minimum_gain": "",
                "repetitions": 3,
            },
        },
        "pair": {
            "verified": True,
            "baseline": "200ms",
            "candidate": "198ms",
            "unit": "ms",
            "metric": EXPERIMENT["metric"],
            "status": "conditional",
            "reason": "",
            "delta": "-2ms",
            "relative": "-1%",
        },
    },
}


async def test_all_three_capabilities_required_and_no_approvals():
    for mcp in (_build_offline_server(), *(build(AGENT - {cap}) for cap in AGENT)):
        assert {tool.name for tool in await mcp.list_tools()}.isdisjoint(BOTH)
    tools = {tool.name: tool for tool in await build(AGENT).list_tools()}
    assert set(tools) - {tool.name for tool in await build().list_tools()} == BOTH
    for name in BOTH:
        assert tools[name].annotations.readOnlyHint is (name == READ)
        assert tools[name].inputSchema["additionalProperties"] is False
    assert "use_ai" not in tools[PROPOSE].inputSchema["properties"]


@respx.mock
async def test_private_draft_sends_only_approved_fields_and_no_ai():
    mcp = build(AGENT)
    route = respx.post(URL + "/review").respond(json=DRAFT)
    result = (await mcp.call_tool(PROPOSE, {**ARGS, "goal": " private objective "}))[1]
    assert result == DRAFT
    assert len(respx.calls) == 1
    assert json.loads(route.calls.last.request.content) == {
        "revision": 3,
        "goal": "private objective",
        "source_keys": KEYS,
        "direction": "",
        "minimum_gain": "",
        "repetitions": 3,
        "use_ai": False,
    }


@respx.mock
async def test_metadata_hides_review_and_replay_and_keeps_holds_separate():
    mcp = build(AGENT)
    hold = copy.deepcopy(DRAFT)
    hold["details"]["pair"].update(
        status="hold", verified=False, reason="missing", delta=None, relative=None
    )
    hold["details"]["can_apply"] = False
    hold["details"]["plan"]["experiment"].update(unit="", metric="")
    replay = {
        **DRAFT,
        "id": "r2",
        "kind": "replay",
        "status": "approved",
        "details": {
            "baseline": "A",
            "candidate": "B",
            "result": {
                "verdict": "pending",
                "reasons": ["private"],
                "count": 1,
                "dataset_version": "v1",
                "split": "test",
                "latency": None,
                "overall": {
                    "question_type": "전체",
                    "count": 1,
                    "baseline_correct": 0,
                    "candidate_correct": 1,
                    "baseline": "0%",
                    "candidate": "100%",
                    "delta": "+100%p",
                },
                "slices": [
                    {
                        "question_type": "Null",
                        "count": 1,
                        "baseline_correct": 0,
                        "candidate_correct": 1,
                        "baseline": "0%",
                        "candidate": "100%",
                        "delta": "+100%p",
                    }
                ],
                "limits": {"minimum_gain": "1", "max_null_drop": "1", "max_latency_increase": "10"},
                "reference_sha256": "a" * 64,
                "predictions_sha256": "b" * 64,
            },
        },
    }
    payload = {"proposals": [hold, replay]}
    respx.get(URL).respond(json=payload)
    metadata = (await mcp.call_tool(READ, PROJECT))[1]
    assert metadata["proposals"] == [
        {k: v for k, v in p.items() if k != "details"} for p in payload["proposals"]
    ]
    assert "private" not in json.dumps(metadata)
    assert (await mcp.call_tool(READ, {**PROJECT, "include_details": True}))[1] == payload


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"confirm": False},
        {"revision": True},
        {"goal": " "},
        {"goal": "private" * 100},
        {"source_keys": KEYS[:1]},
        {"source_keys": KEYS[:1] * 2},
        {"source_keys": ["private", KEYS[0]]},
        {"source_keys": [*KEYS, "c" * 64]},
        {"direction": "best"},
        {"minimum_gain": "-1"},
        {"minimum_gain": "1."},
        {"minimum_gain": "1e3"},
        {"repetitions": 0},
        {"repetitions": 31},
        {"repetitions": True},
        {"use_ai": True},
        {"project_id": "../other"},
    ],
)
async def test_bad_inputs_fail_before_http_without_echoing_private_input(patch):
    with pytest.raises(ToolError) as exc:
        await build(AGENT).call_tool(PROPOSE, {**ARGS, **patch})
    assert "private" not in str(exc.value)
    assert not respx.calls


@respx.mock
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("revision", 4),
        ("revision", True),
        ("status", "approved"),
        ("kind", "replay"),
        ("created_at", "private"),
        ("details.goal", "private other"),
        ("details.source_keys", KEYS[::-1]),
        ("details.plan.experiment.source_keys", KEYS[::-1]),
        ("details.plan.experiment.runs", EXPERIMENT["runs"]),
        ("details.advice.mode", "model"),
        ("details.advice.citations", [1, 3]),
        ("details.advice.citations", [True, 2]),
        ("details.plan.experiment.repetitions", 4),
        ("details.plan.experiment.direction", "higher"),
        ("details.plan.experiment.minimum_gain", "3"),
        ("details.pair.metric", "private metric"),
        ("details.pair.unit", "s"),
        ("details.pair.status", "hold"),
        ("details.pair.delta", None),
        ("details.pair.verified", False),
    ],
)
async def test_wrong_draft_response_is_never_treated_as_approved(field, value):
    draft = copy.deepcopy(DRAFT)
    fields = field.split(".")
    part = draft
    for name in fields[:-1]:
        part = part[name]
    part[fields[-1]] = value
    respx.post(URL + "/review").respond(json=draft)
    with pytest.raises(ToolError) as exc:
        await build(AGENT).call_tool(PROPOSE, ARGS)
    assert len(respx.calls) == 1 and "private" not in str(exc.value)


@respx.mock
async def test_malformed_listing_and_http_detail_are_not_returned_or_retried():
    mcp = build(AGENT)
    route = respx.get(URL).respond(json={"proposals": [DRAFT, DRAFT]})
    with pytest.raises(ToolError) as exc:
        await mcp.call_tool(READ, PROJECT)
    assert "private" not in str(exc.value)
    route.respond(403, json={"detail": "private research"})
    with pytest.raises(ToolError) as exc:
        await mcp.call_tool(READ, PROJECT)
    assert "private" not in str(exc.value)
    respx.post(URL + "/review").respond(409, json={"detail": "private revision"})
    with pytest.raises(ToolError) as exc:
        await mcp.call_tool(PROPOSE, ARGS)
    assert "private" not in str(exc.value)
    assert len(respx.calls) == 3
