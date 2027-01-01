"""Measured responses that used to look convincing despite conflicting evidence."""

import copy
import json

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from tests.unit.test_project_workspace import build
from tests.unit.test_research_agent import AGENT, DRAFT, READ
from tests.unit.test_research_agent import URL as PROPOSALS_URL
from tests.unit.test_research_runs import (
    BENCH_URL,
    BENCHMARK,
    NAME,
    PAIRED,
    PROJECT,
    PROVIDERS,
    REQUIRED,
    RUN,
    URL,
    VALIDATION,
)

DETAIL = {**PROJECT, "include_details": True}


@respx.mock
@pytest.mark.parametrize(
    "corruption",
    [
        {"count": 9},
        {"wins": 8},
        {"losses": -1},
        {"both_correct": True},
        {"candidate_correct": 13},
        {"delta_pp": -8.3},
        {"ci_low_pp": 30},
        {"p_value": 0.001},
        {"verdict": "supported"},
        {"latency_change_pct": 1.0},
    ],
)
async def test_inconsistent_paired_facts_are_never_returned(corruption):
    details = copy.deepcopy(PAIRED)
    details["result"].update(corruption)
    details["program"]["title"] = "private material"
    respx.get(BENCH_URL).respond(
        json={"benchmarks": [{**RUN, "details": details}], "providers": PROVIDERS}
    )
    mcp = build(VALIDATION)
    metadata = (await mcp.call_tool(BENCHMARK, PROJECT))[1]
    assert "private" not in json.dumps(metadata)
    with pytest.raises(ToolError) as exc:
        await mcp.call_tool(BENCHMARK, DETAIL)
    assert "private" not in str(exc.value)


@respx.mock
async def test_raw_answers_are_not_part_of_an_explicit_aggregate_request():
    raw = copy.deepcopy(PAIRED)
    raw["queries"] = "private question"
    raw["program"]["api_key"] = "private credential"
    raw["result"]["answers"] = ["private target"]
    raw["result"]["hypothesis"]["debug"] = "private trace"
    respx.get(BENCH_URL).respond(
        json={"benchmarks": [{**RUN, "details": raw}], "providers": PROVIDERS}
    )
    response = (await build(VALIDATION).call_tool(BENCHMARK, DETAIL))[1]
    assert "private question" not in json.dumps(response)
    assert response["benchmarks"][0]["details"] == PAIRED


@respx.mock
@pytest.mark.parametrize("status", ["failed", "expired", "running", "stopped"])
async def test_unfinished_measures_cannot_be_claimed_as_results(status):
    respx.get(BENCH_URL).respond(
        json={"benchmarks": [{**RUN, "status": status, "details": PAIRED}], "providers": PROVIDERS}
    )
    with pytest.raises(ToolError):
        await build(VALIDATION).call_tool(BENCHMARK, DETAIL)


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"confirmation": {"threshold": "0.9", "verdict": "met"}},
        {"trials": [{"threshold": "0.65"}, {"threshold": "0.65"}]},
        {"recorded": True, "best_threshold": "0.9"},
    ],
)
async def test_untried_or_repeated_thresholds_are_not_independent_confirmation(patch):
    details = {**RUN["details"], **patch}
    respx.get(URL).respond(json={"runs": [{**RUN, "details": details}]})
    with pytest.raises(ToolError):
        await build(REQUIRED).call_tool(NAME, DETAIL)


@respx.mock
async def test_reported_change_cannot_contradict_the_displayed_sources():
    draft = copy.deepcopy(DRAFT)
    draft["details"]["pair"].update(baseline="200ms", candidate="198ms", delta="+2ms")
    respx.get(PROPOSALS_URL).respond(json={"proposals": [draft]})
    with pytest.raises(ToolError):
        await build(AGENT).call_tool(READ, DETAIL)


@respx.mock
async def test_a_replay_cannot_pass_without_a_null_group_or_latency():
    replay = {
        **DRAFT,
        "kind": "replay",
        "details": {
            "baseline": "A",
            "candidate": "B",
            "result": {"verdict": "met", "count": 1, "slices": [], "latency": None},
        },
    }
    respx.get(PROPOSALS_URL).respond(json={"proposals": [replay]})
    with pytest.raises(ToolError):
        await build(AGENT).call_tool(READ, DETAIL)


AUDIT = {
    "eligible": 8,
    "reranked": 8,
    "lexical_misses": 1,
    "baseline_abstentions": 1,
    "candidate_abstentions": 0,
    "retrieved": 12,
    "missed_shortlist": 0,
    "within_shortlist_misses": 0,
    "distinct_targets": 8,
    "by_outcome": {"both": 11, "win": 1, "loss": 0, "neither": 0},
    "warnings": ["small cohort"],
}


@respx.mock
async def test_v2_retrieval_preserves_audit_counts_and_filters_case_level_material():
    details = copy.deepcopy(PAIRED)
    details["protocol"] = "paired-top1-v2"
    details["program"].update(mode="e5", case_review=True)
    details["documents"] = 8
    details["result"]["audit"] = {**AUDIT, "rows": [{"query": "private question"}]}
    respx.get(BENCH_URL).respond(
        json={"benchmarks": [{**RUN, "details": details}], "providers": PROVIDERS}
    )
    response = (await build(VALIDATION).call_tool(BENCHMARK, DETAIL))[1]
    summary = response["benchmarks"][0]["details"]
    assert summary["program"]["case_review"] is True
    assert summary["result"]["audit"] == AUDIT
    assert "private question" not in json.dumps(response)


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"retrieved": 11},
        {"eligible": 9},
        {"reranked": 10},
        {"distinct_targets": 0},
        {"candidate_abstentions": 1},
        {"by_outcome": {**AUDIT["by_outcome"], "both": 12}},
    ],
)
async def test_non_reconciling_aggregate_audits_are_withheld(patch):
    details = copy.deepcopy(PAIRED)
    details["result"]["audit"] = {**AUDIT, **patch}
    respx.get(BENCH_URL).respond(
        json={"benchmarks": [{**RUN, "details": details}], "providers": PROVIDERS}
    )
    with pytest.raises(ToolError):
        await build(VALIDATION).call_tool(BENCHMARK, DETAIL)


@respx.mock
async def test_v2_does_not_promote_zero_gain_while_old_confirmations_remain_readable():
    sample = copy.deepcopy(RUN)
    d = sample["details"]
    d["program"]["minimum_gain"] = "0"
    d["confirmation"].update(
        delta="0%p",
        candidate_correct=1,
        latency_change="+1%",
        candidate_ms="101",
        verdict="met",
        violations=[],
        reasons=[],
    )
    server = build(REQUIRED)
    route = respx.get(URL).respond(json={"runs": [sample]})
    assert (await server.call_tool(NAME, DETAIL))[1]["runs"][0] == sample
    d["evaluator"] = "offline-routing-v2"
    route.respond(json={"runs": [sample]})
    with pytest.raises(ToolError):
        await server.call_tool(NAME, DETAIL)
    d["confirmation"].update(verdict="missed", violations=["accuracy"])
    route.respond(json={"runs": [sample]})
    assert (await server.call_tool(NAME, DETAIL))[1]["runs"][0] == sample


@respx.mock
async def test_a_percentage_ratio_is_verified_too():
    bad = copy.deepcopy(DRAFT)
    bad["details"]["pair"]["relative"] = "+99%"
    respx.get(PROPOSALS_URL).respond(json={"proposals": [bad]})
    with pytest.raises(ToolError):
        await build(AGENT).call_tool(READ, DETAIL)


@respx.mock
async def test_null_drop_cannot_be_hidden_by_a_positive_summary():
    run = copy.deepcopy(RUN)
    run["details"]["trials"][0]["null_delta"] = "-100%p"
    respx.get(URL).respond(json={"runs": [run]})
    with pytest.raises(ToolError):
        await build(REQUIRED).call_tool(NAME, DETAIL)


@respx.mock
async def test_pending_usage_must_fit_the_approved_cap():
    details = copy.deepcopy(PAIRED)
    details["result"] = None
    details["usage"]["pending"] = {"tokens": 20, "cost_microusd": 3000}
    respx.get(BENCH_URL).respond(
        json={
            "benchmarks": [{**RUN, "status": "failed", "details": details}],
            "providers": PROVIDERS,
        }
    )
    with pytest.raises(ToolError):
        await build(VALIDATION).call_tool(BENCHMARK, DETAIL)


@respx.mock
async def test_an_over_narrow_interval_cannot_turn_six_wins_into_supported():
    d = copy.deepcopy(PAIRED)
    d.update(questions=6, completed_pairs=6, routed=6)
    d["result"].update(
        count=6,
        wins=6,
        losses=0,
        both_correct=0,
        both_wrong=0,
        baseline_correct=0,
        candidate_correct=6,
        delta_pp=100,
        ci_low_pp=90,
        ci_high_pp=100,
        p_value=0.03125,
        verdict="supported",
    )
    respx.get(BENCH_URL).respond(
        json={"benchmarks": [{**RUN, "details": d}], "providers": PROVIDERS}
    )
    with pytest.raises(ToolError):
        await build(VALIDATION).call_tool(BENCHMARK, DETAIL)


@respx.mock
async def test_a_real_positive_claim_is_preserved_until_an_audit_disqualifies_it():
    d = copy.deepcopy(PAIRED)
    d.update(questions=30, completed_pairs=30, routed=30)
    low = (2 * (0.0125 ** (1 / 30)) - 1) * 100
    d["result"].update(
        count=30,
        wins=30,
        losses=0,
        both_correct=0,
        both_wrong=0,
        baseline_correct=0,
        candidate_correct=30,
        delta_pp=100,
        ci_low_pp=low,
        ci_high_pp=100,
        p_value=2.0**-29,
        verdict="supported",
    )
    route = respx.get(BENCH_URL)
    route.respond(json={"benchmarks": [{**RUN, "details": d}], "providers": PROVIDERS})
    client = build(VALIDATION)
    assert (await client.call_tool(BENCHMARK, DETAIL))[1]["benchmarks"][0]["details"] == d
    d["result"]["audit"] = {
        **AUDIT,
        "eligible": 30,
        "reranked": 30,
        "retrieved": 30,
        "distinct_targets": 1,
        "by_outcome": {"win": 30, "both": 0, "loss": 0, "neither": 0},
    }
    route.respond(json={"benchmarks": [{**RUN, "details": d}], "providers": PROVIDERS})
    with pytest.raises(ToolError):
        await client.call_tool(BENCHMARK, DETAIL)
    d["result"]["verdict"] = "inconclusive"
    route.respond(json={"benchmarks": [{**RUN, "details": d}], "providers": PROVIDERS})
    assert (await client.call_tool(BENCHMARK, DETAIL))[1]["benchmarks"][0]["details"] == d


@respx.mock
async def test_new_local_model_capability_does_not_disclose_provider_flags():
    providers = {**PROVIDERS, "e5": True}
    respx.get(BENCH_URL).respond(json={"benchmarks": [], "providers": providers})
    for scope in (PROJECT, DETAIL):
        assert (await build(VALIDATION).call_tool(BENCHMARK, scope))[1] == {"benchmarks": []}
