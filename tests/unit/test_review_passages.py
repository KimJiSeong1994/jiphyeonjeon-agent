"""Review excerpts are navigation aids. Only reviewed metric components support deltas."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.knowledge import _index
from scripts.build_review_index import attach_checks, tables
from tests.unit.test_tools_contract import _build


@pytest.fixture
def notes():
    return json.loads(Path("scripts/review_conditions.json").read_text())


def test_compounds_stay_one_cell_and_ratios_are_not_scores():
    result = tables("|Method|Outcome|\n|---|---|\n|A|7.1 / 8.3|\n|B|12 / 100|")
    assert result[0]["rows"][1][1] == "12 / 100"
    assert result[0]["value_kinds"] == {"paired": 2}
    assert result[0]["grade"] == "editorial_only"
    assert not tables("|Method|Outcome|\n|---|---|\n|A|7.1 / ?|\n|B|12/10/2026|")


def test_unmeasured_reviews_link_to_searchable_text_without_numeric_promotion():
    catalog = _index()["posts"]
    for post in catalog.values():
        if post["tables"]:
            continue
        assert post["evidence"]["outcome"] == "no_addressable_table"
        assert post["passages"], post["title"]
        for p in post["passages"]:
            assert p["line"] > 0 and p["grade"] == "editorial_excerpt"
            assert not any(k in p for k in ("checks", "conditions", "verified", "value"))
            assert len(p["text"]) <= 300


async def test_text_lookup_includes_kind_locator_and_snapshot():
    mcp = _build()
    args = {"query": "lightgcn", "passage_kind": "limitations"}
    data = (await mcp.call_tool("search_review_knowledge", args))[1]
    first = data["results"][0]
    assert first["slug"] == "lightgcn"
    assert first["passages"] and first["passages"][0]["kind"] == "limitations"
    assert first["passages"][0]["grade"] == "editorial_excerpt"
    assert first["blob"] and first["review_url"]
    with pytest.raises(ToolError):
        await mcp.call_tool("search_review_knowledge", {**args, "evidence_only": True})


def _cell(method, metric=None):
    c = {"review_slug": "gfm-rag", "line": 58, "row": method, "column": "HotpotQA"}
    if metric:
        c["component"] = metric
    return c


async def test_gfm_metric_selection_is_mandatory_and_bound_to_one_depth():
    mcp = _build()
    args = {"observations": [_cell("ColBERTv2"), _cell("GFM-RAG (한 번 검색)")]}
    for mode in ("evidence", "scenario"):
        blocked = (await mcp.call_tool("compare_papers", {**args, "mode": mode}))[1]
        assert "component" in blocked["comparisons"][0]["missing"]
        assert "difference" not in blocked["comparisons"][0]
    for metric, expected in [("R@2", 13.6), ("R@5", 7.8)]:
        for r in args["observations"]:
            r["component"] = metric
        result = (await mcp.call_tool("compare_papers", args))[1]
        assert result["comparisons"][0]["difference"] == expected
        assert result["comparisons"][0]["difference_unit"] == "%p"
        assert result["observations"][0]["source"]["value"] == "64.7 / 79.3"
    args["observations"][0]["component"] = "R@2"
    mismatch = (await mcp.call_tool("compare_papers", args))[1]
    assert "difference" not in mismatch["comparisons"][0]
    args["observations"][0]["component"] = "arbitrary"
    with pytest.raises(ToolError):
        await mcp.call_tool("compare_papers", args)


async def test_verified_continuation_keeps_original_group_and_step_direction():
    mcp = _build()
    items = [
        dict(review_slug="skillnet", line=32, row=r, column="ALFWorld Seen", component="mean steps")
        for r in ("L34", "L36", "L37")
    ]
    data = (await mcp.call_tool("compare_papers", {"observations": items, "direction": "lower"}))[1]
    assert data["comparisons"][0]["improvement"] == 4.97
    assert "difference" not in data["comparisons"][1]
    assert data["observations"][1]["source"]["continuation_of"] == "L34"
    assert data["observations"][1]["source"]["original_label"] == ""
    assert data["observations"][1]["source"]["row_labels"]["모델"] == "DeepSeek V3.2"


def test_checks_reject_unproven_inherited_labels_and_duplicate_component_names(notes):
    note = next(n for n in notes if n["slug"] == "skillnet" and n["line"] == 32)
    for case in ("anchor", "members", "components"):
        test = copy.deepcopy(note)
        group = test["groups"][0]
        if case == "anchor":
            group["continuation_sources"]["L36"] = "L37"
        elif case == "members":
            group["row_labels"]["L36"]["모델"] = "Gemini 2.5 Pro"
        else:
            group["components"][1]["metric"] = group["components"][0]["metric"]
        post = copy.deepcopy(_index()["posts"]["skillnet"])
        with pytest.raises(ValueError):
            attach_checks({"skillnet": post}, [test])


def test_excerpt_keeps_page_references_and_ignores_other_lines_and_code():
    from scripts.build_review_index import passages

    text = """# 2. 한계
[원문](https://arxiv.org/pdf/2512.12345v1#page=1)
~~~
코드 블록 속 문장을 근거로 제안하면 실패한다.
~~~
저자는 Fig. 2, No. 3, pp. 12–14와 p. 17에서 이 방법의 한계를 구체적으로 설명한다. 다음 문장이다.
## 참고문헌 및 자료
다른 논문의 실험 결과를 설명하는 링크와 문헌을 여기에 쓴다.
"""
    (excerpt,) = passages(text)
    assert excerpt["kind"] == "limitations" and excerpt["line"] == 6
    assert excerpt["text"] == text.splitlines()[5].split(" 다음")[0]
    assert excerpt["line_links"] == []


def test_passage_search_does_not_match_unrelated_table_summary_or_terms(monkeypatch):
    from jiphyeonjeon_mcp import knowledge

    post = copy.deepcopy(_index()["posts"]["gfm-rag"])
    post["passages"] = [
        {"kind": "limitations", "text": "비용 한계", "section": "검토"},
        {"kind": "method", "text": "HiddenTerm", "section": "설계"},
    ]
    post["tables"][0]["header"].append("HiddenTerm")
    post["summary"] = "HiddenTerm"
    post["evidence"]["terms"] = {"model": {"HiddenTerm": 4}}
    catalog = {"revision": "pinned", "posts": {"gfm-rag": post}}
    monkeypatch.setattr(knowledge, "_index", lambda: catalog)
    assert not knowledge.search_knowledge("HiddenTerm", 1, passage_kind="limitations")["matches"]
    assert knowledge.search_knowledge("HiddenTerm", 1, passage_kind="method")["matches"] == 1
    assert knowledge.search_knowledge("비용", 1, passage_kind="limitations")["matches"] == 1


async def test_all_pending_reviews_are_discoverable_in_one_queue():
    from scripts.build_review_index import coverage

    mcp = _build()
    steps = coverage(_index())["review_steps"]
    found = set()
    for step, count in steps.items():
        offset = 0
        while offset is not None:
            args = {"query": "*", "review_step": step, "limit": 10, "offset": offset}
            result = (await mcp.call_tool("search_review_knowledge", args))[1]
            assert result["matches"] == count
            for post in result["results"]:
                assert post["evidence"]["outcome"] == "needs_source_review"
                assert post["evidence"]["review_step"] == step
                assert post["slug"] not in found
                assert all(t["checked_measurements"] == 0 for t in post["tables"])
                if step == "check_cited_page":
                    assert any(post["arxiv"] + "#page=" in t.get("url", "") for t in post["tables"])
                if step == "locate_reference":
                    assert any(t.get("nearby_references") for t in post["tables"])
                found.add(post["slug"])
            offset = result["next_offset"]
    assert found == {
        slug
        for slug, p in _index()["posts"].items()
        if p["evidence"]["outcome"] == "needs_source_review"
    }
    for conflict in (
        {"outcome": "no_addressable_table"},
        {"evidence_only": True},
        {"table_line": 1},
    ):
        with pytest.raises(ToolError):
            await mcp.call_tool(
                "search_review_knowledge",
                {"query": "*", "review_step": "identify_paper", **conflict},
            )


async def test_namesake_identity_and_different_metric_pairs_in_one_table(notes):
    note = next(n for n in notes if n["slug"] == "graphgpt" and n["line"] == 54)
    post = copy.deepcopy(_index()["posts"]["graphgpt"])
    for wrong in (
        {"identity": {**note["identity"], "line": 4}},
        {"identity": {**note["identity"], "doi": "10.0000/other"}},
        {"url": "https://arxiv.org/pdf/2401.00529v1#page=7"},
    ):
        with pytest.raises(ValueError):
            attach_checks({"graphgpt": post}, [{**note, **wrong}])
    mcp = _build()
    for paper in ("2310.13023", "2310.13023v3", "2401.00529", "2310.13023v2"):
        data = (
            await mcp.call_tool(
                "search_review_knowledge",
                {
                    "query": paper,
                    "evidence_only": True,
                    "table_kind": "paired",
                },
            )
        )[1]
        matches = [r for r in data["results"] if r["slug"] == "graphgpt"]
        assert bool(matches) == (paper in ("2310.13023", "2310.13023v3"))
    group = note["groups"][-1]
    observations = [
        dict(review_slug="graphgpt", line=54, row=v, column=group["column"], component="AP")
        for v in group["values"]
    ]
    data = (await mcp.call_tool("compare_papers", {"observations": observations}))[1]
    assert data["comparisons"][0]["difference"] == -0.214
    assert data["comparisons"][0]["difference_unit"] == "score"
    observations[0]["component"] = "Accuracy"
    with pytest.raises(ToolError):
        await mcp.call_tool("compare_papers", {"observations": observations})


@pytest.mark.parametrize("mode", ["evidence", "scenario"])
@pytest.mark.parametrize("column", ["R@5", "MRR"])
async def test_excluded_measurements_cannot_be_used_with_declared_controls(mode, column):
    observations = [
        dict(
            review_slug="spectrag",
            line=336,
            row=row,
            column=column,
            dataset="MultiHopRAG",
            split="test",
            model="common",
            budget="10",
            protocol="same",
            unit="score",
        )
        for row in ("LightRAG", "NaiveRAG" if column == "MRR" else "SpectRAG")
    ]
    result = (
        await _build().call_tool("compare_papers", {"observations": observations, "mode": mode})
    )[1]
    warning = result["observations"][1]["source"]["warning"]
    assert warning["kind"] == "excluded_measurement" and warning["reasons"] and warning["url"]
    assert "measurement_status" in result["comparisons"][0]["missing"]
    assert "difference" not in result["comparisons"][0]


def test_exclusions_cannot_overlap_checked_cells_or_drift_to_another_column(notes):
    note = next(n for n in notes if n["slug"] == "spectrag")
    for col in ("R@2", "not-a-column"):
        post = copy.deepcopy(_index()["posts"]["spectrag"])
        note["exclusions"]["column"] = {col: "conflict"}
        with pytest.raises(ValueError):
            attach_checks({"spectrag": post}, [note])


async def test_search_for_a_cutoff_requires_that_exact_checked_metric():
    mcp = _build()

    async def search(query):
        page = (
            await mcp.call_tool(
                "search_review_knowledge", {"query": query, "evidence_only": True, "limit": 10}
            )
        )[1]
        return {p["slug"]: [t["line"] for t in p["tables"]] for p in page["results"]}

    assert "spectrag" not in await search("R@1")
    assert "spectrag" not in await search("R@5")
    assert (await search("R@10"))["spectrag"] == [336]
    assert (await search("R@2"))["gfm-rag"] == [58]
    assert "r4t" in await search("Recall@5K")
