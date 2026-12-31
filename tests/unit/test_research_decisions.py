"""Research decisions must retain evidence, provenance and ownership boundaries."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from tests.unit.test_tools_contract import _build

ROOT = "http://backend.test/api"
PROJECTS = ROOT + "/me/research-projects"


def _claim(i: int, value: str, method: str = "table_cell") -> dict:
    return {
        "id": f"c{i}",
        "source_paper_id": "p1",
        "text": f"Model {i} Recall {value}",
        "claim_type": "statistical",
        "verification_status": "verified",
        "verification_method": method,
        "evidence": f"Model {i} | Recall | {value}",
        "evidence_source": {
            "paper_id": "p1",
            "section": "Results",
            "scope": "full_text",
            "page": 7,
            "table": "Table 2",
            "row": f"Model {i}",
            "column": "Recall",
            "value": value,
            "chunk_index": 0,
        },
    }


def _detail(claims: list, session: str = "s1") -> None:
    respx.get(ROOT + "/deep-review/verification/s1").respond(
        json={"session_id": session, "claims": claims}
    )


@respx.mock
async def test_legacy_and_mismatched_proof_cannot_be_promoted():
    respx.get(ROOT + "/deep-review/report/s1").respond(
        json={"verification_stats": {"total_claims": 5}, "report_markdown": "# Report"}
    )
    _detail(
        [
            _claim(1, "51%"),
            _claim(2, "60%", "exact_match"),
            _claim(3, "70%", "similarity_exact"),
            {**_claim(4, "80%"), "source_paper_id": "foreign"},
            _claim(5, "90%", "similarity_fallback"),
        ]
    )
    mcp = _build()
    brief = (await mcp.call_tool("get_review_report", {"session_id": "s1"}))[1]["answer_brief"]
    assert [c["id"] for c in brief["metrics"]] == ["c1"]
    assert brief["metrics"][0]["evidence_source"]["page"] == 7
    assert brief["counts"]["cautions"] == 4
    detail = (await mcp.call_tool("get_review_evidence", {"session_id": "s1", "offset": 3}))[1]
    assert detail["total"] == 5 and len(detail["claims"]) == 2
    assert all(row["verification_status"] == "unverified" for row in detail["claims"])


def _input(i: int, **overrides):
    return {
        "session_id": "s1",
        "claim_id": f"c{i}",
        "dataset": "NQ",
        "split": "test",
        "model": "8B",
        "budget": "8k",
        "protocol": "same retriever, top 5",
        **overrides,
    }


@respx.mock
async def test_compare_uses_evidence_and_refuses_different_or_missing_conditions():
    _detail(
        [
            _claim(1, "69.01%"),
            _claim(2, "69.33%"),
            _claim(3, "80%"),
            _claim(4, "75%"),
            _claim(5, "80%", "similarity_exact"),
        ]
    )
    rows = [_input(1), _input(2), _input(3, model="70B"), _input(4, budget=None), _input(5)]
    payload = (
        await _build().call_tool("compare_papers", {"observations": rows, "mode": "scenario"})
    )[1]
    assert len(respx.calls) == 1
    a, b, c, d = payload["comparisons"]
    assert a["difference"] == 0.32 and a["difference_unit"] == "%p"
    assert "model" in b["mismatched"] and "difference" not in b
    assert "budget" in c["missing"] and "difference" not in c
    assert "evidence" in d["missing"] and "difference" not in d
    assert payload["observations"][0]["source"]["table"] == "Table 2"
    assert "budget" in payload["experiment"]["controls"]


@respx.mock
async def test_wrong_session_and_injection_fail_closed():
    _detail([_claim(1, "45%")], "s2")
    mcp = _build()
    for session in ("s1", "../private"):
        with pytest.raises(ToolError):
            await mcp.call_tool("get_review_evidence", {"session_id": session})
    assert len(respx.calls) == 1


@respx.mock
async def test_project_append_preserves_existing_notes_and_protects_stale_revision():
    project = {
        "id": "pr1",
        "revision": 2,
        "name": "demo",
        "goal": "8B",
        "findings": "original",
        "conflicts": "old",
        "questions": "why",
        "entries": [{"kind": "history", "id": "ch"}],
    }
    respx.get(PROJECTS).respond(json=[project])
    put = respx.put(PROJECTS + "/pr1?revision=2").mock(
        side_effect=lambda request: httpx.Response(
            200, json={**json.loads(request.content), "id": "pr1", "revision": 3}
        )
    )
    mcp = _build(projects=True)
    args = {
        "project_id": "pr1",
        "revision": 2,
        "decision": "Measure latency",
        "review_ids": ["s1", "s1"],
    }
    await mcp.call_tool("record_research_decision", args)
    saved = json.loads(put.calls[0].request.content)
    assert saved["entries"] == [*project["entries"], {"kind": "reviews", "id": "s1"}]
    assert saved["findings"].startswith("original") and "Measure latency" in saved["findings"]
    assert saved["conflicts"] == "old"
    for change in ({"revision": 1}, {"project_id": "missing"}):
        with pytest.raises(ToolError):
            await mcp.call_tool("record_research_decision", {**args, **change})
    assert put.call_count == 1


@respx.mock
async def test_public_review_graph_and_table_lookup_are_local():
    mcp = _build()
    result = (await mcp.call_tool("search_review_knowledge", {"query": "2502.11371v3"}))[1]
    assert result["results"][0]["slug"] == "rag-vs-graphrag-systematic-evaluation"
    review = result["results"][0]
    assert review["related"] and review["tables"]
    assert result["indexed_reviews"] >= 250
    assert not respx.calls


@respx.mock
async def test_comparison_from_real_review_and_incompatible_model_size():
    mcp = _build()
    slug = "rag-vs-graphrag-systematic-evaluation"
    table = (await mcp.call_tool("search_review_knowledge", {"query": slug, "table_line": 280}))[1]
    assert table["url"].endswith("2502.11371v3#page=20")

    def cell(row):
        return {
            "review_slug": slug,
            "line": 280,
            "row": row,
            "column": "MultiHop Overall",
            "dataset": "MultiHop-RAG",
            "model": "Llama 3.1-8B",
        }

    payload = (
        await mcp.call_tool(
            "compare_papers",
            {
                "observations": [
                    cell("8B RAG, token matched"),
                    cell("8B Community Local"),
                    cell("70B Community Local"),
                ],
                "direction": "higher",
                "target": "check temporal QA",
            },
        )
    )[1]
    first, second = payload["comparisons"]
    assert first == {
        "status": "conditional",
        "index": 1,
        "difference": -0.32,
        "difference_unit": "%p",
        "improvement": -0.32,
    }
    assert "difference" not in second and "model" in second["mismatched"]
    assert payload["observations"][0]["source"]["basis"] == "editorial_transcription"
    assert not respx.calls


@respx.mock
async def test_claim_metadata_must_match_the_displayed_evidence():
    first = _claim(1, "50%")
    second = _claim(2, "55%")
    second["evidence_source"]["value"] = "95%"
    _detail([first, second])
    mcp = _build()
    data = (await mcp.call_tool("compare_papers", {"observations": [_input(1), _input(2)]}))[1]
    assert "difference" not in data["comparisons"][0]
    assert data["observations"][1]["source"]["basis"] == "unverified"
    with pytest.raises(ToolError):
        await mcp.call_tool("compare_papers", {"observations": [_input(1), _input(2, value="99%")]})


@respx.mock
async def test_create_project_and_list_return_minimum_information():
    mcp = _build(projects=True)
    project = {
        "id": "new",
        "revision": 1,
        "name": "RAG",
        "findings": "sensitive",
        "questions": "private",
    }
    project.update(goal="Use 8B", conflicts="", entries=[])
    create = respx.post(PROJECTS).mock(
        side_effect=lambda request: httpx.Response(
            201, json={**json.loads(request.content), "id": "new", "revision": 1}
        )
    )
    respx.get(PROJECTS).respond(json=[project])
    result = (
        await mcp.call_tool(
            "record_research_decision",
            {"name": "RAG", "goal": "Use 8B", "decision": "Hold", "status": "deferred"},
        )
    )[1]
    assert "findings" not in result
    assert "deferred" in json.loads(create.calls[0].request.content)["findings"]
    listing = (await mcp.call_tool("get_research_project", {}))[1]
    assert listing["projects"] == [result]
    detail = (await mcp.call_tool("get_research_project", {"project_id": "new"}))[1]
    assert detail["findings"] == "sensitive"
    assert not any("research_project" in t.name for t in await _build().list_tools())


@respx.mock
async def test_untrusted_link_does_not_mutate_and_server_conflict_is_not_retried():
    mcp = _build(projects=True)
    invalid = {"project_id": "pr1", "revision": 1, "decision": "test", "review_ids": ["../private"]}
    with pytest.raises(ToolError):
        await mcp.call_tool("record_research_decision", invalid)
    assert not respx.calls
    project = {
        "id": "pr1",
        "revision": 1,
        "name": "demo",
        "goal": "8B",
        "findings": "",
        "conflicts": "",
        "questions": "",
        "entries": [],
    }
    respx.get(PROJECTS).respond(json=[project])
    put = respx.put(PROJECTS + "/pr1?revision=1").respond(409, json={"detail": "stale"})
    with pytest.raises(ToolError):
        await mcp.call_tool("record_research_decision", {**invalid, "review_ids": []})
    assert put.call_count == 1


@respx.mock
async def test_proposed_conflicts_are_traceable_and_block_a_winner():
    a, b = _claim(1, "71%"), _claim(2, "76%")
    b["source_paper_id"] = b["evidence_source"]["paper_id"] = "p2"
    respx.get(ROOT + "/deep-review/verification/s1").respond(
        json={
            "session_id": "s1",
            "claims": [a, b],
            "cross_references": [
                {"relation": "contradicts", "claim_a": a, "claim_b": b},
                {"relation": "supports", "claim_a": a, "claim_b": {"id": "foreign"}},
            ],
        }
    )
    mcp = _build()
    rows = (await mcp.call_tool("get_review_evidence", {"session_id": "s1"}))[1]["claims"]
    assert len(rows[0]["proposed_links"]) == 1
    assert rows[0]["proposed_links"][0]["claim_id"] == "c2"
    result = (
        await mcp.call_tool(
            "compare_papers",
            {"observations": [_input(1), _input(2)], "direction": "higher", "minimum_gain": 1},
        )
    )[1]
    assert result["comparisons"][0]["missing"] == ["conflict_review"]
    assert "difference" not in result["comparisons"][0]


@respx.mock
async def test_minimum_cost_reduction_and_missing_units():
    claims = [_claim(1, "20.0 ms"), _claim(2, "17.5 ms"), _claim(3, "17.5")]
    for row in claims:
        row["text"] = row["text"].replace("Recall", "Latency")
        row["evidence"] = row["evidence"].replace("Recall", "Latency")
        row["evidence_source"]["column"] = "Latency"
        row["evidence_source"]["conditions"] = {
            k: v for k, v in _input(1).items() if k not in {"session_id", "claim_id"}
        }
    _detail(claims)
    args = {
        "observations": [_input(1), _input(2), _input(3)],
        "direction": "lower",
        "minimum_gain": 2,
    }
    results = (await _build().call_tool("compare_papers", args))[1]["comparisons"]
    assert results[0]["difference"] == -2.5 and results[0]["improvement"] == 2.5
    assert results[0]["meets_declared_threshold"] is True
    assert results[1]["missing"] == ["unit"] and "difference" not in results[1]


def test_all_indexed_tables_can_be_resolved_without_dangling_links():
    from jiphyeonjeon_mcp.knowledge import _index, review_table

    index = _index()
    assert len(index["revision"]) == 40
    for slug, post in index["posts"].items():
        assert set(post["links"]) <= index["posts"].keys()
        for table in post["tables"]:
            result = review_table(slug, table["line"])
            assert result["rows"] == table["rows"]
            assert len(set(table["header"])) == len(table["header"])
            assert all(len(row) == len(table["header"]) for row in result["rows"])
