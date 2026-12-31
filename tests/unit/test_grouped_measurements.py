"""Non-scalar observations must retain their exact coordinates and qualifications."""

from __future__ import annotations

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.knowledge import review_table
from scripts.build_review_index import tables
from tests.unit.test_tools_contract import _build


def test_repeated_rows_keep_original_fields_and_location():
    found = tables("|Model|Method|F1|\n|---|---|---|\n|A|base|80|\n|A|ours|82|")
    assert len(found) == 1
    table = found[0]
    assert table["addressing"] == "source_line"
    assert table["header"][1:] == ["Model", "Method", "F1"]
    assert table["rows"] == [["L3", "A", "base", "80"], ["L4", "A", "ours", "82"]]


def test_continuation_is_a_hint_not_a_cell_rewrite():
    result = tables("|Set|Method|Score|\n|---|---|---|\n|dev|A|13|\n||B|14|\n|test|C|14|\n||D|16|")
    assert result[0]["rows"][1] == ["L4", "", "B", "14"]
    assert result[0]["continuations"] == {"L4": "L3", "L6": "L5"}
    assert not tables("|Set|Method|Score|\n|---|---|---|\n||B|13|\n||C|14|")


def test_non_scalar_values_are_discoverable_without_erasing_qualifiers():
    result = tables("|Method|F1|\n|---|---|\n|A|84.30 ± 0.25|\n|B|89%†|\n|C|[1, 2]|")
    assert result[0]["rows"][0][1] == "84.30 ± 0.25"
    assert result[0]["rows"][1][1] == "89%†"
    assert result[0]["value_kinds"]["uncertainty"] == 1
    assert result[0]["value_kinds"]["footnote"] == 1


@pytest.mark.parametrize("mode", ["evidence", "scenario"])
async def test_planning_values_never_pass_as_measured_results(mode):
    args = [
        dict(
            review_slug="wfm",
            line=149,
            row=row,
            column="HotpotQA",
            model="same",
            budget="20",
            dataset="HotpotQA",
            split="held-out",
            protocol="Recall@20",
            unit="score",
        )
        for row in ("RAPTOR", "WFM")
    ]
    out = (await _build().call_tool("compare_papers", {"observations": args, "mode": mode}))[1]
    assert "difference" not in out["comparisons"][0]
    assert "measurement_status" in out["comparisons"][0]["missing"]
    assert out["observations"][0]["source"]["warning"]["line"] > 0


async def test_reviewed_spread_needs_explicit_mean_and_keeps_uncertainty():
    items = [
        {"review_slug": "agent-memory-distillation", "line": 271, "row": k, "column": "AppWorld"}
        for k in ("Zero-shot", "AMD")
    ]
    mcp = _build()
    args = {"observations": items, "direction": "higher", "minimum_gain": 1}
    refused = (await mcp.call_tool("compare_papers", args))[1]
    assert "difference" not in refused["comparisons"][0]
    assert "statistic" in refused["comparisons"][0]["missing"]
    args["statistic"] = "mean"
    response = (await mcp.call_tool("compare_papers", args))[1]
    pair = response["comparisons"][0]
    assert pair["difference"] == 35.12 and pair["difference_unit"] == "%p"
    assert "meets_declared_threshold" not in pair
    assert response["observations"][0]["source"]["value"] == "14.48 ± 0.69"
    assert response["observations"][1]["source"]["dispersion"] == "0.91"
    assert response["observations"][1]["source"]["statistic"] == {
        "center": "mean",
        "spread": "sd",
        "runs": 5,
    }
    assert pair["significance"] == "not_assessed"


async def test_unreviewed_group_is_readable_but_cannot_drive_decisions():
    t = review_table("atlaskv", 170)
    assert t["addressing"] == "source_line" and t["continuations"]
    items = [
        dict(
            review_slug="atlaskv",
            line=170,
            row=r[0],
            column=t["header"][4],
            unit="score",
            model="test",
            budget="3k",
            dataset="Enron",
            split="test",
            protocol="top1",
        )
        for r in t["rows"][:2]
    ]
    out = (await _build().call_tool("compare_papers", {"observations": items, "mode": "scenario"}))[
        1
    ]
    assert "difference" not in out["comparisons"][0]
    assert "row_review" in out["comparisons"][0]["missing"]


async def test_cost_is_bound_to_framework_task_and_number_of_agents():
    def entry(line, coord):
        return {"review_slug": "agentprune", "line": line, "row": coord, "column": "비용"}

    args = {
        "observations": [
            entry(249, "L251"),
            entry(249, "L252"),
            entry(249, "L258"),
            entry(272, "L275"),
        ],
        "direction": "lower",
    }
    payload = (await _build().call_tool("compare_papers", args))[1]
    ok, different_framework, different_budget = payload["comparisons"]
    assert ok["difference_unit"] == "USD" and ok["improvement"] == 1.444
    assert "model" in different_framework["mismatched"]
    assert "budget" in different_budget["mismatched"]
    assert payload["experiment"]["baseline"] == "MMLU · AutoGen"


async def test_recovered_results_can_be_filtered_by_review_state_and_kind():
    mcp = _build()
    result = (
        await mcp.call_tool(
            "search_review_knowledge",
            {"query": "*", "outcome": "needs_source_review", "table_kind": "uncertainty"},
        )
    )[1]
    assert result["matches"] > 0
    for review in result["results"]:
        assert review["evidence"]["outcome"] == "needs_source_review"
        assert all(t["value_kinds"]["uncertainty"] for t in review["tables"])
    todo = (
        await mcp.call_tool(
            "search_review_knowledge", {"query": "*", "outcome": "no_addressable_table"}
        )
    )[1]
    assert todo["matches"] > 0 and all(not r["tables"] for r in todo["results"])
    with pytest.raises(ToolError):
        await mcp.call_tool(
            "search_review_knowledge",
            {"query": "*", "evidence_only": True, "outcome": "needs_source_review"},
        )


async def test_uncertainty_does_not_leak_to_other_metrics_or_rewrite_raw_text():
    mcp = _build()
    refs = [
        {"review_slug": "agent-memory-distillation", "line": 271, "row": row, "column": "AppWorld"}
        for row in ("Zero-shot", "AMD")
    ]
    refs.append(
        {
            "review_slug": "agent-memory-distillation",
            "line": 226,
            "row": "Qwen3-4B AMD",
            "column": "AppWorld",
        }
    )
    data = (await mcp.call_tool("compare_papers", {"observations": refs, "statistic": "mean"}))[1]
    assert data["observations"][0]["source"]["value"] == "14.48 ± 0.69"
    assert "statistic" in data["comparisons"][1]["missing"]
    assert "difference" not in data["comparisons"][1]
