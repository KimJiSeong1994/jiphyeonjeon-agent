"""Source annotations are attached to exact review cells, never to neighboring numbers."""

from __future__ import annotations

import copy
import json

import pytest

from jiphyeonjeon_mcp.knowledge import _index
from scripts.build_review_index import attach_checks, coverage, tables
from tests.unit.test_tools_contract import _build


def test_keep_late_tables_and_preserve_uncertainty_and_footnotes():
    text = "\n\n".join(["|Model|F1|\n|---|---|\n|A|1.20|\n|B|3.4|" for _ in range(3)])
    text += "\n\n|Model|F1|\n|---|---|\n|A|**3.14**|\n|B|2.28*|\n|C|3.55 ± 0.15|"
    found = tables(text)
    assert len(found) == 4
    assert found[3]["rows"] == [["A", "3.14"], ["B", "2.28*"], ["C", "3.55 ± 0.15"]]
    assert found[3]["line"] == 16


@pytest.mark.parametrize(
    "text",
    [
        "|A|B|\n|---|---|\n|x|1|\n|x|2|",
        "|A|B|\n|---|---|\n|x|1|\n||2|",
        "|A|B|\n|---|---|\n|x|1|\n|y|2|3|",
        "|A|B|\n|---|---|\n|x|1|\n|y\\|z|2|",
        "~~~\n|A|B|\n|---|---|\n|x|1|\n~~~",
    ],
)
def test_bad_layout_cannot_create_coordinates(text):
    assert not tables(text)


def test_checked_records_are_pinned_to_the_exact_review_and_values():
    from pathlib import Path

    notes = json.loads(Path("scripts/review_conditions.json").read_text())
    n = notes[0]
    posts = copy.deepcopy(_index()["posts"])
    entry = posts[n["slug"]]
    table = next(t for t in entry["tables"] if t["line"] == n["line"])
    table.pop("checks", None)
    entry["blob"] = "different"
    assert attach_checks(posts, [n]) == [n["slug"]]
    assert not table.get("checks")
    entry["blob"] = n["blob"]
    for row in table["rows"]:
        row[1:] = ["99999"] * (len(row) - 1)
    with pytest.raises(ValueError):
        attach_checks(posts, [n])


def test_every_published_review_has_a_traceable_audit_outcome():
    catalog = _index()
    assert len(catalog["posts"]) >= 260
    for post in catalog["posts"].values():
        assert post["blob"] and post["evidence"]["outcome"]
        assert post["evidence"]["view"] in ("deep", "easy")
        assert "sources" in post["evidence"]
        for t in post["tables"]:
            assert bool(t.get("checks")) == (t["grade"] == "source_checked_subset")
            assert t["line"] > 0 and t["end_line"] > t["line"]
            assert t["grade"] in {"source_checked_subset", "editorial_only"}


async def test_cross_column_original_vs_candidate_and_a_calculated_difference():
    mcp = _build()

    def cell(row, column):
        return {
            "review_slug": "hipporag2-from-rag-to-memory",
            "line": 160,
            "row": row,
            "column": column,
        }

    result = (
        await mcp.call_tool(
            "compare_papers",
            {
                "observations": [
                    cell("2Wiki", "NV-Embed-v2 F1"),
                    cell("2Wiki", "HippoRAG 2 F1"),
                    cell("NQ", "HippoRAG 2 F1"),
                    cell("2Wiki", "차이"),
                ],
                "direction": "higher",
            },
        )
    )[1]
    ok, different, derived = result["comparisons"]
    assert ok["difference"] == 9.5 and ok["difference_unit"] == "score"
    assert result["experiment"]["baseline"] == "NV-Embed-v2 F1"
    assert result["experiment"]["candidates"][0] == "HippoRAG 2 F1"
    assert "difference" not in different and "dataset" in different["mismatched"]
    assert "difference" not in derived
    assert result["observations"][0]["source"]["original_table"] == "Table 2"
    assert not result["observations"][3]["source"].get("original_table")


async def test_evidence_filter_returns_usable_limited_groups():
    mcp = _build()
    result = (
        await mcp.call_tool("search_review_knowledge", {"query": "AppWorld", "evidence_only": True})
    )[1]
    assert result["checked_reviews"] >= 6
    review = next(r for r in result["results"] if r["slug"] == "agent-memory-distillation")
    assert all(t["checked_cells"] >= 2 for t in review["tables"])
    assert "rows" not in review["tables"][0]
    assert any(t["line"] == 296 for t in review["tables"])
    assert all("checks" not in t for t in review["tables"])
    detail = (
        await mcp.call_tool("search_review_knowledge", {"query": review["slug"], "table_line": 296})
    )[1]
    assert detail["checks"] and detail["grade"] == "source_checked_subset"


def test_every_audited_pair_resolves_only_within_its_group():
    from decimal import Decimal
    from itertools import combinations

    from jiphyeonjeon_mcp.tools.decisions import Observation, _compare, _observation

    pairs = measurements = cells = 0
    for slug, post in _index()["posts"].items():
        for t in post["tables"]:
            checked = {}
            for group in t.get("checks", []):
                resolved = []
                for member in group["members"]:
                    row = group.get("row", member)
                    column = group.get("column", member)
                    component = group.get("component")
                    item = Observation(
                        review_slug=slug,
                        line=t["line"],
                        row=row,
                        column=column,
                        component=component,
                    )
                    record = _observation(item, [], group.get("statistic", {}).get("center"))
                    assert record["source"]["grade"] == "source_checked"
                    assert record["conditions"] == group["conditions"] and not record["assumed"]
                    assert record["source"]["method"] == member
                    assert record["source"]["url"] == group["url"]
                    if component:
                        index = group["component_order"].index(component)
                        assert index == group["component_index"]
                        assert (
                            record["value"] == record["source"]["value"].split("/")[index].strip()
                        )
                    assert (row, column, component) not in checked
                    checked[row, column, component] = record
                    resolved.append(record)
                for a, b in combinations(resolved, 2):
                    result = _compare(a, b, "evidence")
                    assert result["status"] == "conditional", (slug, t["line"], result)
                    assert result["difference"] == float(Decimal(b["value"]) - Decimal(a["value"]))
                    pairs += 1
            if checked:
                measurements += len(checked)
                cells += len({(r, c) for r, c, _ in checked})
                first = next(iter(checked.values()))
                for row in t["rows"]:
                    for column in t["header"][1:]:
                        other = _observation(
                            Observation(
                                review_slug=slug, line=t["line"], row=row[0], column=column
                            ),
                            [],
                        )
                        if (row[0], column, None) not in checked:
                            assert other["source"]["grade"] == "editorial_only"
                            assert "conditions" not in other["source"]
                        if other["source"].get("group") != first["source"]["group"]:
                            assert "difference" not in _compare(first, other, "evidence")
    report = coverage(_index())
    assert pairs == report["distinct_pairs"] >= 1732
    assert measurements == report["checked_measurements"] >= 1079
    assert cells == report["checked_cells"] >= 971


async def test_version_specific_discovery_and_filtered_table_lookup():
    from mcp.server.fastmcp.exceptions import ToolError

    mcp = _build()
    data = (
        await mcp.call_tool(
            "search_review_knowledge", {"query": "2502.14802v2", "evidence_only": True}
        )
    )[1]
    assert data["results"][0]["slug"] == "hipporag2-from-rag-to-memory"
    data = (
        await mcp.call_tool(
            "search_review_knowledge", {"query": "2502.14802v1", "evidence_only": True}
        )
    )[1]
    assert data["results"] == []
    with pytest.raises(ToolError):
        await mcp.call_tool(
            "search_review_knowledge",
            {"query": "hipporag2-from-rag-to-memory", "evidence_only": True, "table_line": 220},
        )


async def test_checked_catalog_pagination_and_pinned_observation():
    from mcp.server.fastmcp.exceptions import ToolError

    mcp = _build()
    args = {"query": "*", "evidence_only": True, "limit": 10}
    first = (await mcp.call_tool("search_review_knowledge", args))[1]
    pages = list(first["results"])
    current = first
    while current["next_offset"] is not None:
        assert current["next_offset"] == len(pages)
        current = (
            await mcp.call_tool(
                "search_review_knowledge", {**args, "offset": current["next_offset"]}
            )
        )[1]
        assert current["results"]
        pages.extend(current["results"])
    assert len(pages) == first["matches"]
    assert len({r["slug"] for r in pages}) == first["checked_reviews"] == first["matches"]
    checked = next(r for r in pages if r["slug"] == "g-retriever")
    table = (
        await mcp.call_tool(
            "search_review_knowledge",
            {"query": checked["slug"], "table_line": 67, "evidence_only": True},
        )
    )[1]
    group = table["checks"][0]
    observations = [
        {
            "review_slug": checked["slug"],
            "review_blob": checked["blob"],
            "line": 67,
            "row": v,
            "column": group["column"],
        }
        for v in (group["members"][0], group["members"][-1])
    ]
    result = (await mcp.call_tool("compare_papers", {"observations": observations}))[1]
    assert result["comparisons"][0]["difference"] == 13.53
    assert "proceedings.neurips.cc" in result["observations"][0]["source"]["url"]
    observations[1]["review_blob"] = "0" * 40
    with pytest.raises(ToolError, match="판본"):
        await mcp.call_tool("compare_papers", {"observations": observations})


def test_invalid_release_and_duplicate_citation_rejected():
    from pathlib import Path

    source = json.loads(Path("scripts/review_conditions.json").read_text())[0]
    for mutation in ("version", "duplicate", "incomplete"):
        post = copy.deepcopy(_index()["posts"][source["slug"]])
        note = copy.deepcopy(source)
        if mutation == "version":
            note["url"] = note["url"].replace("v3", "v4")
        if mutation == "duplicate":
            note["groups"].append(note["groups"][0])
        if mutation == "incomplete":
            del note["groups"][0]["conditions"]["budget"]
        with pytest.raises(ValueError):
            attach_checks({note["slug"]: post}, [note])


def test_domain_terms_are_navigation_only():
    from scripts.build_review_index import _terms

    terms = _terms(
        [
            "Robert used GQA for retrieval. HotpotQA and Qwen3-4B.",
            "Run 8k tokens on H100. See https://example.org/MMLU",
        ]
    )
    assert terms["dataset"] == {"HotpotQA": 1}
    assert terms["model"] == {"Qwen3-4B": 1}
    assert terms["budget"]["H100"] == 2
