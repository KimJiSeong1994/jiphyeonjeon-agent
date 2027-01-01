"""Hybrid retrieval is opt-in and ranking diagnostics contain aggregates only."""

import copy
import json

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from tests.unit.test_project_workspace import ASK, BASE, CAPS, QUESTION, SOURCED, build
from tests.unit.test_research_receipts import AUDIT, DETAIL
from tests.unit.test_research_runs import (
    BENCH_URL,
    BENCHMARK,
    PAIRED,
    PROJECT,
    PROVIDERS,
    RUN,
    VALIDATION,
)

CAPABILITIES = CAPS | {"research_discovery"}
QUERY = {**QUESTION, **PROJECT}
ANSWER = {"question": QUESTION["question"], "sources": [SOURCED]}
INFO = {"mode": "hybrid", "reason": "ok", "candidate_count": 7}


@respx.mock
async def test_semantic_requires_both_explicit_opt_in_and_server_support():
    old, new = build(), build(CAPABILITIES)
    assert {t.name for t in await old.list_tools()} == {t.name for t in await new.list_tools()}
    for server, value in [(old, True), (new, 1), (new, "true")]:
        with pytest.raises(ToolError):
            await server.call_tool(ASK, {**QUERY, "semantic": value})
    assert not respx.calls
    route = respx.post(BASE + "/query").respond(json={**ANSWER, "search_info": INFO})
    for server in (old, new):
        for args in (QUERY, {**QUERY, "semantic": False}):
            assert (await server.call_tool(ASK, args))[1] == ANSWER
            assert json.loads(route.calls.last.request.content) == QUESTION


@respx.mock
@pytest.mark.parametrize(
    "reason", ["ok", "busy", "too_long", "insufficient", "unavailable", "error"]
)
async def test_semantic_reports_actual_route_only(reason):
    info = {**INFO, "mode": "hybrid" if reason == "ok" else "terms", "reason": reason}
    route = respx.post(BASE + "/query").respond(
        json={**ANSWER, "search_info": {**info, "raw": "private"}}
    )
    result = (await build(CAPABILITIES).call_tool(ASK, {**QUERY, "semantic": True}))[1]
    assert result == {**ANSWER, "search_info": info}
    assert json.loads(route.calls.last.request.content) == {**QUESTION, "semantic": True}
    # Leave room for the server's 60s local model deadline and rechecking sources.
    assert route.calls.last.request.extensions["timeout"]["read"] >= 70


@respx.mock
@pytest.mark.parametrize(
    "info",
    [
        None,
        {**INFO, "candidate_count": True},
        {**INFO, "candidate_count": 97},
        {**INFO, "candidate_count": -1},
        {**INFO, "reason": "private"},
        {**INFO, "mode": "terms"},
        {**INFO, "reason": "busy"},
    ],
)
async def test_invalid_semantic_receipt_is_not_silently_ignored(info):
    respx.post(BASE + "/query").respond(json={**ANSWER, "search_info": info})
    with pytest.raises(ToolError) as exc:
        await build(CAPABILITIES).call_tool(ASK, {**QUERY, "semantic": True})
    assert "private" not in str(exc.value)


def hybrid():
    d = copy.deepcopy(PAIRED)
    d["program"].update(mode="hybrid", top_k=8)
    d.update(documents=8, judged_multiple=1, protocol="paired-top1-v3")
    r = d["result"]
    r["audit"] = AUDIT.copy()
    base = dict(depth=8, top1=11, top5=11, topk=11, any1=12, any5=12, anyk=12, mrr=11 / 12)
    r["discovery"] = {
        "k": 8,
        "judged_multiple": 1,
        "paths": {
            "lexical": {**base, "any1": 11, "any5": 11, "anyk": 11},
            "incumbent5": {**base, "depth": 5},
            "incumbent": {**base, "topk": 12, "mrr": (11 + 1 / 8) / 12},
            "hybrid": {**base, "top1": 12, "top5": 12, "topk": 12, "mrr": 1.0},
        },
        "paired": {
            key: r[key]
            for key in ("wins", "losses", "delta_pp", "p_value", "ci_low_pp", "ci_high_pp")
        },
    }
    return d


def respond(d, status="completed"):
    respx.get(BENCH_URL).respond(
        json={
            "benchmarks": [{**RUN, "details": d, "status": status}],
            "providers": {**PROVIDERS, "hybrid": True},
        }
    )


@respx.mock
async def test_hybrid_exposes_only_requested_and_verified_aggregates():
    d = hybrid()
    raw = copy.deepcopy(d)
    diag = raw["result"]["discovery"]
    diag.update(relevant_ids=["private"], ranking=[{"rank": 1}])
    diag["paths"]["hybrid"]["positions"] = [1]
    diag["paired"]["target"] = "private"
    respond(raw)
    server = build(VALIDATION)
    meta = (await server.call_tool(BENCHMARK, PROJECT))[1]
    assert "details" not in meta["benchmarks"][0]
    assert (await server.call_tool(BENCHMARK, DETAIL))[1] == {"benchmarks": [{**RUN, "details": d}]}


@respx.mock
async def test_an_incomplete_hybrid_run_has_no_ranking_claims():
    d = hybrid()
    d.update(result=None, completed_pairs=1)
    respond(d, "running")
    result = (await build(VALIDATION).call_tool(BENCHMARK, DETAIL))[1]
    assert result["benchmarks"][0]["details"] == d


@respx.mock
async def test_secondary_tie_is_independent_of_the_primary_win_at_depth_five():
    d = hybrid()
    d["program"]["top_k"] = 5
    diag = d["result"]["discovery"]
    diag["k"] = 5
    d["judged_multiple"] = diag["judged_multiple"] = 0
    paths = diag["paths"]
    paths["lexical"]["depth"] = paths["hybrid"]["depth"] = 5
    paths["incumbent"] = paths["incumbent5"] = paths["hybrid"].copy()
    bound = 100 * (1 - 0.0125 ** (1 / 12))
    diag["paired"].update(wins=0, delta_pp=0, ci_low_pp=-bound, ci_high_pp=bound)
    respond(d)
    response = (await build(VALIDATION).call_tool(BENCHMARK, DETAIL))[1]
    assert response["benchmarks"][0]["details"] == d


@respx.mock
@pytest.mark.parametrize(
    "key,value",
    [
        ("protocol", "paired-top1-v2"),
        ("program.mode", "e5"),
        ("judged_multiple", 2),
        ("result.discovery", None),
        ("result.audit", None),
        ("result.discovery.k", 7),
        ("result.discovery.judged_multiple", 0),
        ("result.discovery.paths.hybrid.depth", 5),
        ("result.discovery.paths.lexical.topk", 12),
        ("result.discovery.paths.incumbent5.topk", 12),
        ("result.discovery.paths.incumbent.any1", 10),
        ("result.discovery.paths.incumbent.anyk", 13),
        ("result.discovery.paths.incumbent.top5", True),
        ("result.discovery.paths.incumbent.mrr", 1.0),
        ("result.discovery.paths.incumbent.mrr", (11 + 0.139) / 12),
        ("result.discovery.paths.hybrid.top1", 11),
        ("result.discovery.paired.losses", 1),
        ("result.discovery.paired.delta_pp", 8),
        ("result.discovery.paired.ci_low_pp", -5),
        ("result.discovery.paired.ci_high_pp", 10),
        ("result.discovery.paired.p_value", 0.001),
    ],
)
async def test_hybrid_rejects_incoherent_rankings_and_secondary_comparison(key, value):
    d = hybrid()
    target = d
    *path, field = key.split(".")
    for item in path:
        target = target[item]
    target[field] = value
    respond(d)
    with pytest.raises(ToolError):
        await build(VALIDATION).call_tool(BENCHMARK, DETAIL)


def near_ties(rank=2):
    """Eleven first-place targets, one target at the given rank, one promotion."""
    d = hybrid()
    result = d["result"]
    diag = result["discovery"]
    bound = 100 * (1 - 0.0125 ** (1 / 12))
    for paired in (result, diag["paired"]):
        paired.update(wins=0, delta_pp=0, ci_low_pp=-bound, ci_high_pp=bound)
    result.update(candidate_correct=11, both_wrong=1)
    result["audit"].update(
        within_shortlist_misses=1, by_outcome=dict(both=11, win=0, loss=0, neither=1)
    )
    diag["paths"]["hybrid"].update(top1=11, mrr=(11 + 1 / rank) / 12)
    diag["near_ties"] = dict(version="ko-bigram-v1", swaps=1, wins=1, losses=0, top1=12)
    return d


@respx.mock
@pytest.mark.parametrize(
    ("rank", "swaps", "wins", "losses"), [(2, 1, 1, 0), (2, 0, 0, 0), (2, 2, 1, 1), (3, 2, 0, 1)]
)
async def test_near_ties_are_optional_aggregate_only_and_do_not_change_primary_results(
    rank, swaps, wins, losses
):
    expected = near_ties(rank)
    expected["result"]["discovery"]["near_ties"].update(
        swaps=swaps, wins=wins, losses=losses, top1=11 + wins - losses
    )
    raw = copy.deepcopy(expected)
    raw["result"]["discovery"]["near_ties"].update(
        queries=["private"], ranks=[1, 2], source="private"
    )
    respond(raw)
    server = build(VALIDATION)
    assert "details" not in (await server.call_tool(BENCHMARK, PROJECT))[1]["benchmarks"][0]
    actual = (await server.call_tool(BENCHMARK, DETAIL))[1]["benchmarks"][0]["details"]
    assert actual == expected
    assert "private" not in json.dumps(actual["result"]["discovery"]["near_ties"])


@respx.mock
@pytest.mark.parametrize(
    ("rank", "patch"),
    [
        (2, {"version": "private"}),
        (2, {"wins": True}),
        (2, {"swaps": "1"}),
        (2, {"losses": -1}),
        (2, {"top1": 11}),
        (2, {"top1": 13, "wins": 2, "swaps": 2}),
        (2, {"swaps": 0}),
        (2, {"losses": 1, "top1": 11}),
        (2, {"swaps": 9, "wins": 1, "losses": 8, "top1": 4}),
        (2, {"swaps": 2}),
        (2, {"wins": 0, "top1": 11}),  # The only incorrect target is second.
        (3, {}),  # A third-place target cannot be promoted by swapping first and second.
    ],
)
async def test_near_ties_reject_impossible_transitions_and_invalid_types(rank, patch):
    d = near_ties(rank)
    d["result"]["discovery"]["near_ties"].update(**patch)
    respond(d)
    with pytest.raises(ToolError) as exc:
        await build(VALIDATION).call_tool(BENCHMARK, DETAIL)
    assert "private" not in str(exc.value)
