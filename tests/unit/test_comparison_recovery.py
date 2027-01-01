"""Opt-in baseline recovery must never change the original pair's verdict."""

from copy import deepcopy
from itertools import product

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp import knowledge
from jiphyeonjeon_mcp.server import _build_offline_server
from tests.unit.test_research_decisions import _claim, _detail, _input
from tests.unit.test_tools_contract import _build

BASELINE = {
    "review_slug": "hipporag-neurobiologically-inspired-long-term-memory",
    "line": 176,
    "row": "HippoRAG (ColBERTv2)",
    "column": "HotpotQA R@5",
}
CANDIDATE = {
    "review_slug": "gfm-rag",
    "line": 58,
    "row": "GFM-RAG (한 번 검색)",
    "column": "HotpotQA",
    "component": "R@5",
}


async def _recover(first=BASELINE, second=CANDIDATE, **options):
    return (
        await _build_offline_server().call_tool(
            "compare_papers",
            {"observations": [first, second], "recover_baseline": True, **options},
        )
    )[1]


@pytest.fixture
def candidate_table(monkeypatch):
    original = knowledge._index()
    post = deepcopy(original["posts"]["gfm-rag"])
    monkeypatch.setattr(
        knowledge, "_index", lambda: {**original, "posts": {**original["posts"], "gfm-rag": post}}
    )
    return next(t for t in post["tables"] if t["line"] == 58)


@respx.mock
async def test_opt_in_keeps_original_pair_and_returns_separate_sourced_delta():
    mcp = _build_offline_server()
    args = {"observations": [BASELINE, CANDIDATE], "direction": "higher", "minimum_gain": 1}
    initial = (await mcp.call_tool("compare_papers", args))[1]
    assert "recovery" not in initial
    result = (await mcp.call_tool("compare_papers", {**args, "recover_baseline": True}))[1]
    recovery = result.pop("recovery")
    assert result == initial
    assert result["comparisons"][0]["status"] == "not_comparable"
    assert recovery["status"] == "conditional" and recovery["candidate_index"] == 1
    assert recovery["difference"] == 9.4 and recovery["difference_unit"] == "%p"
    assert recovery["caveat"] and "meets_declared_threshold" not in recovery
    baseline = recovery["baseline"]
    source = baseline["source"]
    candidate = initial["observations"][1]["source"]
    assert baseline["value"] == "77.7" and candidate["selected_value"] == "87.1"
    assert source["group"] == candidate["group"] and source["component"] == "R@5"
    assert source["row"] == BASELINE["row"] and source["column"] == "HotpotQA"
    assert source["blob"] == candidate["blob"] and source["original_table"] == "Table 1"
    assert source["url"] == candidate["url"] and source["caveat"]
    assert source["slug"] == "gfm-rag" and not respx.calls


async def test_other_dataset_uses_reloaded_cell_even_if_its_value_differs(candidate_table):
    row = next(r for r in candidate_table["rows"] if r[0] == BASELINE["row"])
    row[2] = "40.9 / 50.0"
    result = await _recover(
        {**BASELINE, "column": "MuSiQue R@5"}, {**CANDIDATE, "column": "MuSiQue"}
    )
    assert result["observations"][0]["value"] == "51.9"
    assert result["recovery"]["baseline"]["value"] == "50.0"
    assert result["recovery"]["difference"] == 8.2


@pytest.mark.parametrize(
    "controls,candidate,options",
    [
        ({"row": "RAPTOR (ColBERTv2)"}, {}, {}),
        ({"column": "MuSiQue R@5"}, {}, {}),
        ({}, {"component": "R@2"}, {}),
        ({}, {"component": None}, {}),
        ({"model": "ColBERTv2"}, {}, {}),
        ({"budget": "5 passages"}, {}, {}),
        ({"protocol": "single-step retrieval"}, {}, {}),
        ({"model": "70B"}, {}, {}),
        ({}, {"model": "70B"}, {}),
        ({}, {"row": BASELINE["row"]}, {}),
        ({}, {}, {"direction": "lower"}),
    ],
)
async def test_abstains_on_non_matches_and_declared_constraints(controls, candidate, options):
    result = await _recover({**BASELINE, **controls}, {**CANDIDATE, **candidate}, **options)
    assert result["comparisons"][0]["status"] == "not_comparable"
    assert result["recovery"]["status"] == "not_comparable" and result["recovery"]["reason"]
    assert "difference" not in result["recovery"]


async def test_pinned_original_cannot_be_replaced_and_stale_blob_is_rejected():
    blob = knowledge.review_table(BASELINE["review_slug"], 176)["blob"]
    result = await _recover({**BASELINE, "review_blob": blob})
    assert result["recovery"]["status"] == "not_comparable"
    with pytest.raises(ToolError, match="판본"):
        await _recover({**BASELINE, "review_blob": "0" * 40})


@pytest.mark.parametrize("damage", ["duplicate", "excluded", "ambiguous_group"])
async def test_duplicate_or_excluded_member_cannot_be_promoted(candidate_table, damage):
    table = candidate_table
    if damage == "duplicate":
        table["checks"][1]["members"].append(BASELINE["row"])
    elif damage == "excluded":
        table["exclusions"] = {"row": {BASELINE["row"]: "excluded"}}
        table["exclusion_source"] = table["url"]
    else:
        table["checks"].append(deepcopy(table["checks"][1]))
    result = await _recover()
    assert result["recovery"]["status"] == "not_comparable"
    assert "difference" not in result["recovery"]


@respx.mock
async def test_no_recovery_for_scenarios_private_observations_or_multiple_candidates():
    assert "recovery" not in await _recover(mode="scenario")
    assert "recovery" not in await _recover({**CANDIDATE, "row": BASELINE["row"]})
    args = {"observations": [BASELINE, CANDIDATE, CANDIDATE], "recover_baseline": True}
    assert "recovery" not in (await _build_offline_server().call_tool("compare_papers", args))[1]
    _detail([_claim(1, "51%")])
    args["observations"] = [_input(1), CANDIDATE]
    result = (await _build().call_tool("compare_papers", args))[1]
    assert "recovery" not in result and len(respx.calls) == 1


async def test_two_public_tables_in_both_directions_for_every_reviewed_method_pair():
    """64 directed checks in two reports. These are fixtures, not independent questions."""
    mcp = _build_offline_server()
    shared = ["ColBERTv2", "HippoRAG (ColBERTv2)"]
    hippo = [*shared, "RAPTOR (ColBERTv2)", "Proposition (ColBERTv2)"]
    gfm = [*shared, "G-Retriever (논문의 기준선)", "GFM-RAG (한 번 검색)"]
    for dataset, a, b in product(("HotpotQA", "MuSiQue"), hippo, gfm):
        scalar = {**BASELINE, "row": a, "column": f"{dataset} R@5"}
        paired = {**CANDIDATE, "row": b, "column": dataset}
        for first, second in ((scalar, paired), (paired, scalar)):
            payload = (
                await mcp.call_tool(
                    "compare_papers",
                    {"observations": [first, second], "recover_baseline": True},
                )
            )[1]
            assert payload["comparisons"][0]["status"] == "not_comparable"
            recovery = payload["recovery"]
            if first["row"] not in shared or first["row"] == second["row"]:
                assert recovery["status"] == "not_comparable" and "difference" not in recovery
                continue
            direct = (
                await mcp.call_tool(
                    "compare_papers",
                    {"observations": [{**second, "row": first["row"]}, second]},
                )
            )[1]
            assert recovery["status"] == "conditional"
            assert recovery["baseline"] == direct["observations"][0]
            assert recovery["difference"] == direct["comparisons"][0]["difference"]
