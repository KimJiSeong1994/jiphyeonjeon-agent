"""A project run list is private, status-only by default and never actionable via MCP."""

import json

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.server import _build_offline_server
from tests.unit.test_project_workspace import BASE, CAPS, build

NAME = "get_project_experiments"
REQUIRED = {*CAPS, "research_agent", "research_search"}
URL = BASE + "/agent/runs"
PROJECT = {"project_id": "project1"}
TRIAL = {
    "threshold": "0.65",
    "count": 2,
    "routed": 1,
    "baseline_correct": 1,
    "candidate_correct": 2,
    "delta": "+50%p",
    "null_delta": "0%p",
    "baseline_ms": "100",
    "candidate_ms": "101",
    "latency_change": "+1%",
    "verdict": "met",
    "violations": [],
    "reasons": [],
}
RUN = {
    "id": "run-id",
    "status": "completed",
    "revision": 2,
    "created_at": "2027-01-01T12:00:00+00:00",
    "updated_at": "2027-01-01T12:05:00+00:00",
    "details": {
        "program": {
            "title": "private hypothesis",
            "baseline": "A",
            "candidate": "B",
            "model_version": "M",
            "router_version": "R",
            "strategy": "adaptive",
            "thresholds": ["0.65", "0.90"],
            "max_candidates": 1,
            "patience": 1,
            "max_evaluations": 4,
            "max_seconds": 30,
            "minimum_gain": "1",
            "max_null_drop": "1",
            "max_latency_increase": "10",
        },
        "manifest": {
            "dataset_version": "v1",
            "explore_count": 2,
            "confirm_count": 2,
            "explore_digest": "a" * 64,
            "confirm_digest": "b" * 64,
            "reference_sha256": "c" * 64,
            "predictions_sha256": "d" * 64,
        },
        "version": 2,
        "evaluator": "offline-routing-v1",
        "events": [],
        "trials": [{**TRIAL, "kept": True, "rationale": "baseline"}],
        "confirmation": {
            **TRIAL,
            "verdict": "missed",
            "violations": ["latency"],
            "candidate_ms": "125",
            "latency_change": "+25%",
            "reasons": ["private guardrail"],
        },
        "phase": "confirm",
        "best_threshold": "0.65",
        "recorded": False,
        "reason": "ok",
        "evaluated_rows": 4,
        "non_improvements": 0,
        "draft_expires_at": "2027-01-02",
        "started_at": "2027-01-01",
        "deadline_at": "2027-01-01",
    },
}
PAIRED = {
    "program": {
        "title": "private trial",
        "minimum_gain": "1",
        "max_latency_increase": "10",
        "mode": "tfidf",
        "top_k": 2,
        "threshold": "0.50",
        "max_seconds": 30,
    },
    "questions": 12,
    "routed": 8,
    "completed_pairs": 12,
    "recorded": False,
    "model_version": "tfidf",
    "baseline": "BM25+",
    "documents": 2,
    "corpus_sha256": "a" * 64,
    "queries_sha256": "b" * 64,
    "quote_id": "c" * 64,
    "protocol": "paired-top1-v1",
    "reason": "",
    "deadline_at": "2027-01-02",
    "budget": {
        "max_tokens": 0,
        "max_cost_microusd": 0,
        "max_calls": 0,
        "usd_per_million": None,
        "model": "tfidf",
    },
    "approved_caps": {"max_tokens": 0, "max_cost_microusd": 0},
    "usage": {"calls": 0, "cost_microusd": 0, "tokens": 0, "day": "2027-01-01", "pending": None},
    "result": {
        "count": 12,
        "baseline_correct": 11,
        "candidate_correct": 12,
        "wins": 1,
        "losses": 0,
        "both_correct": 11,
        "both_wrong": 0,
        "delta_pp": 100 / 12,
        "ci_low_pp": -30.48728969,
        "ci_high_pp": 42.67915231,
        "p_value": 1.0,
        "confidence_method": "paired",
        "verdict": "inconclusive",
        "baseline_p95_ms": 100.0,
        "candidate_p95_ms": 102.0,
        "latency_change_pct": 2.0,
        "reasons": ["insufficient evidence"],
        "hypothesis": {
            "question": "Retry?",
            "change": "inputs",
            "control": "order",
            "falsifier": "miss",
        },
    },
}


@pytest.mark.parametrize(
    ("extra", "count"),
    [
        (set(), 19),
        ({"project_evidence"}, 22),
        ({"project_evidence", "research_agent"}, 24),
        ({"project_evidence", "research_agent", "research_search"}, 25),
        ({"project_evidence", "research_agent", "research_search", "research_validation"}, 26),
        ({"project_evidence", "research_agent", "research_logic"}, 25),
        (
            {
                "project_evidence",
                "research_agent",
                "research_search",
                "research_validation",
                "research_logic",
            },
            27,
        ),
    ],
)
async def test_negotiated_tool_counts_for_prior_and_current_servers(extra, count):
    base = {
        "search",
        "papers",
        "deep_review",
        "bookmarks",
        "curriculum",
        "explore",
        "autofigure",
        "blog",
        "recommendations",
        "research_projects",
    }
    names = {tool.name for tool in await build(base | extra).list_tools()}
    assert len(names) == count
    assert (NAME in names) == ("research_search" in extra)
    assert ("get_project_benchmarks" in names) == ("research_validation" in extra)
    assert ("check_project_argument" in names) == ("research_logic" in extra)


async def test_experiment_monitor_is_the_only_new_tool_and_requires_the_full_capability_set():
    for server in (_build_offline_server(), *(build(REQUIRED - {c}) for c in REQUIRED)):
        assert NAME not in {tool.name for tool in await server.list_tools()}
    older = {tool.name for tool in await build(REQUIRED - {"research_search"}).list_tools()}
    tools = {tool.name: tool for tool in await build(REQUIRED).list_tools()}
    assert set(tools) - older == {NAME}
    assert tools[NAME].annotations.readOnlyHint is True
    schema = tools[NAME].inputSchema
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"project_id", "include_details"}
    assert schema["properties"]["include_details"]["default"] is False


@respx.mock
async def test_metadata_does_not_disclose_goals_thresholds_or_confirmation_scores():
    statuses = ["draft", "queued", "running", "paused", "completed", "stopped", "failed", "expired"]
    runs = [{**RUN, "id": f"run-{i}", "status": s} for i, s in enumerate(statuses)]
    for r in runs:
        if r["status"] != "completed":
            r["details"] = {
                **RUN["details"],
                "trials": [],
                "best_threshold": None,
                "phase": "explore",
                "confirmation": None,
                "evaluated_rows": 0,
            }
    route = respx.get(URL).respond(json={"runs": runs})
    mcp = build(REQUIRED)
    for args in (PROJECT, {**PROJECT, "include_details": False}):
        result = (await mcp.call_tool(NAME, args))[1]
        assert result == {"runs": [{k: v for k, v in r.items() if k != "details"} for r in runs]}
        assert "private" not in json.dumps(result)
    assert (await mcp.call_tool(NAME, {**PROJECT, "include_details": True}))[1] == {"runs": runs}
    assert len(respx.calls) == route.call_count == 3
    assert all(not c.request.content and not c.request.url.params for c in route.calls)
    route.respond(json={"runs": []})
    assert (await mcp.call_tool(NAME, PROJECT))[1] == {"runs": []}


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"include_details": "true"},
        {"include_details": 1},
        {"action": "start"},
        {"confirm": True},
        {"predictions": "private file"},
        {"project_id": "../other"},
    ],
)
async def test_no_implicit_detail_opt_in_or_remote_actions(patch):
    with pytest.raises(ToolError) as exc:
        await build(REQUIRED).call_tool(NAME, {**PROJECT, **patch})
    assert "private" not in str(exc.value)
    assert not respx.calls


@respx.mock
@pytest.mark.parametrize(
    "payload",
    [
        {"runs": [RUN, RUN]},
        {"runs": [RUN], "extra": "private data"},
        {"runs": [{**RUN, "status": "private"}]},
        {"runs": [{**RUN, "id": "private/path"}]},
        {"runs": [{**RUN, "revision": True}]},
        {"runs": [{**RUN, "created_at": "private"}]},
        {"runs": [{**RUN, "updated_at": "private"}]},
        {"runs": [{**RUN, "details": "private"}]},
        {"runs": [{**RUN, "title": "private data"}]},
    ],
)
async def test_unexpected_or_ambiguous_receipts_do_not_leak_backend_details(payload):
    respx.get(URL).respond(json=payload)
    with pytest.raises(ToolError) as exc:
        await build(REQUIRED).call_tool(NAME, PROJECT)
    assert "private" not in str(exc.value)


@respx.mock
async def test_access_denial_does_not_leak_the_other_account():
    respx.get(URL).respond(status_code=404, json={"detail": "private goal"})
    with pytest.raises(ToolError) as exc:
        await build(REQUIRED).call_tool(NAME, {**PROJECT, "include_details": True})
    assert "private" not in str(exc.value)


BENCHMARK = "get_project_benchmarks"
VALIDATION = REQUIRED | {"research_validation"}
BENCH_URL = BASE + "/agent/benchmarks"
PROVIDERS = {"minilm": True, "embedding": {"enabled": True, "secret": "provider-only"}}


async def test_validation_requires_all_prior_capabilities_and_has_no_write_tool():
    for server in (_build_offline_server(), *(build(VALIDATION - {c}) for c in VALIDATION)):
        assert BENCHMARK not in {tool.name for tool in await server.list_tools()}
    prior = {tool.name for tool in await build(REQUIRED).list_tools()}
    tools = {tool.name: tool for tool in await build(VALIDATION).list_tools()}
    assert set(tools) - prior == {BENCHMARK}
    assert tools[BENCHMARK].annotations.readOnlyHint is True
    schema = tools[BENCHMARK].inputSchema
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"project_id", "include_details"}
    assert schema["properties"]["include_details"]["default"] is False


@respx.mock
async def test_benchmark_details_are_opt_in_and_never_expose_provider_settings():
    server = build(VALIDATION)
    states = ["running", "completed", "failed", "stopped", "expired"]
    records = [
        {
            **RUN,
            "id": key,
            "status": key,
            "details": PAIRED
            if key == "completed"
            else {**PAIRED, "result": None, "completed_pairs": 0},
        }
        for key in states
    ]
    route = respx.get(BENCH_URL).respond(json={"benchmarks": records, "providers": PROVIDERS})
    for arg in (PROJECT, {**PROJECT, "include_details": False}):
        public = (await server.call_tool(BENCHMARK, arg))[1]
        assert public == {
            "benchmarks": [{k: v for k, v in row.items() if k != "details"} for row in records]
        }
        assert "private" not in json.dumps(public)
    details = (await server.call_tool(BENCHMARK, {**PROJECT, "include_details": True}))[1]
    assert details == {"benchmarks": records}
    assert "provider-only" not in json.dumps(details)
    assert route.call_count == len(respx.calls) == 3
    assert all(not c.request.content and not c.request.url.params for c in route.calls)


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"include_details": 1},
        {"include_details": "true"},
        {"action": "start"},
        {"stop": True},
        {"max_cost_microusd": 1000},
        {"project_id": "../other"},
        {"queries": "private questions"},
        {"allow_external": True},
    ],
)
async def test_reject_benchmark_action_with_no_api_request(patch):
    with pytest.raises(ToolError) as exc:
        await build(VALIDATION).call_tool(BENCHMARK, {**PROJECT, **patch})
    assert "private" not in str(exc.value)
    assert not respx.calls


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"benchmarks": [RUN, RUN]},
        {"benchmarks": [{**RUN, "status": "draft"}]},
        {"benchmarks": [{**RUN, "status": "queued"}]},
        {"benchmarks": [{**RUN, "id": "private/x"}]},
        {"benchmarks": [{**RUN, "details": "private"}]},
        {"benchmarks": [{**RUN, "revision": False}]},
        {"benchmarks": [{**RUN, "created_at": "private"}]},
        {"providers": {"minilm": "private"}},
        {"extra": "private"},
    ],
)
async def test_bad_benchmark_receipt_never_discloses_private_inputs(patch):
    respx.get(BENCH_URL).respond(json={"benchmarks": [RUN], "providers": PROVIDERS, **patch})
    with pytest.raises(ToolError) as exc:
        await build(VALIDATION).call_tool(BENCHMARK, {**PROJECT, "include_details": True})
    assert "private" not in str(exc.value)
    assert "provider-only" not in str(exc.value)


@respx.mock
async def test_benchmark_denial_is_generic():
    respx.get(BENCH_URL).respond(status_code=404, json={"detail": "private title"})
    with pytest.raises(ToolError) as exc:
        await build(VALIDATION).call_tool(BENCHMARK, PROJECT)
    assert "private" not in str(exc.value)
