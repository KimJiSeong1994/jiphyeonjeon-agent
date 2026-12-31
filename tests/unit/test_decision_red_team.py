"""Cases where a plausible-looking answer must not pass as a measured improvement."""

from __future__ import annotations

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from tests.unit.test_research_decisions import PROJECTS, _claim, _detail, _input
from tests.unit.test_tools_contract import _build


@pytest.mark.parametrize(
    "claim", ["Model 2 Recall 70%", "Model 1 Recall 99%", "Model 1 never reached 70% Recall."]
)
@respx.mock
async def test_correct_cell_but_wrong_statement(claim):
    _detail([{**_claim(1, "70%"), "text": claim}])
    result = (await _build().call_tool("get_review_evidence", {"session_id": "s1"}))[1]
    assert result["claims"][0]["verification_status"] == "unverified"


@pytest.mark.parametrize(
    "first,second",
    [
        ({"dataset": "not reported"}, {"dataset": "not reported"}),
        ({"budget": "N.A."}, {"budget": "N.A."}),
        ({"protocol": "알 수 없음"}, {"protocol": "알 수 없음"}),
        ({}, {}),
    ],
)
@respx.mock
async def test_absent_or_assumed_controls_do_not_unlock_default_delta(first, second):
    _detail([_claim(1, "81%"), _claim(2, "87%")])
    args = {"observations": [_input(1, **first), _input(2, **second)]}
    data = (await _build().call_tool("compare_papers", args))[1]
    assert "difference" not in data["comparisons"][0]
    args["mode"] = "scenario"
    scenario = (await _build().call_tool("compare_papers", args))[1]["comparisons"][0]
    if first:
        assert "difference" not in scenario
    else:
        assert scenario["status"] == "scenario" and scenario["difference"] == 6


@respx.mock
async def test_arbitrary_percent_and_wrong_direction_do_not_clear_threshold():
    def row(slug, line, metric, name, unit):
        return {
            "review_slug": slug,
            "line": line,
            "column": metric,
            "row": name,
            "unit": unit,
            "dataset": "local",
            "split": "test",
            "budget": "8k",
            "model": "8B",
            "protocol": "qa",
        }

    for observations in [
        [row("a-mem", 197, "F1", name, "%") for name in ("LoCoMo", "MemGPT")],
        [
            row("causal-foundation-models", 368, "CPU CATE 처리시간 중앙값(초)", name, "ms")
            for name in ("CausalPFN", "Do-PFN")
        ],
    ]:
        with pytest.raises(ToolError):
            await _build().call_tool(
                "compare_papers", {"observations": observations, "mode": "scenario"}
            )
    rows = [
        row("causal-foundation-models", 368, "CPU CATE 처리시간 중앙값(초)", name, "s")
        for name in ("CausalPFN", "Do-PFN")
    ]
    result = (
        await _build().call_tool(
            "compare_papers",
            {"observations": rows, "direction": "higher", "minimum_gain": 1, "mode": "scenario"},
        )
    )[1]
    assert result["comparisons"][0]["expected_direction"] == "lower"
    assert "meets_declared_threshold" not in result["comparisons"][0]


@respx.mock
async def test_native_controls_and_duplicate_cell_identity():
    first = _claim(1, "80%")
    second = _claim(2, "82%")
    for row in (first, second):
        row["evidence_source"]["conditions"] = {
            k: v for k, v in _input(1).items() if k not in {"session_id", "claim_id"}
        }
    _detail([first, second, {**first, "id": "c3"}])
    args = {"observations": [_input(1), _input(2), _input(3)]}
    results = (await _build().call_tool("compare_papers", args))[1]["comparisons"]
    assert results[0]["difference"] == 2 and "difference" not in results[1]
    args["observations"] = [_input(1, model="70B"), _input(2, model="70B")]
    blocked = (await _build().call_tool("compare_papers", args))[1]["comparisons"][0]
    assert "model" in blocked["mismatched"] and "difference" not in blocked


@pytest.mark.parametrize(
    "reply",
    [
        {"id": "p", "revision": 1},
        {"id": "p", "revision": True},
        {"id": "q", "revision": 2},
        {"id": "p", "revision": 3},
    ],
)
@respx.mock
async def test_unconfirmed_project_write_is_not_a_success(reply):
    doc = {
        "id": "p",
        "revision": 1,
        "name": "Test",
        "goal": "goal",
        "findings": "before",
        "entries": [],
        "conflicts": "",
        "questions": "",
    }
    respx.get(PROJECTS).respond(json=[doc])
    respx.put(PROJECTS + "/p?revision=1").respond(json=reply)
    with pytest.raises(ToolError):
        await _build(projects=True).call_tool(
            "record_research_decision", {"project_id": "p", "revision": 1, "decision": "keep"}
        )
    assert len(respx.calls) == 2


@respx.mock
async def test_legacy_model_claim_is_not_verified_and_duplicate_ids_are_unusable():
    model = {
        **_claim(1, "70%", "model"),
        "text": "The method always improves recall.",
        "claim_type": "methodological",
    }
    _detail([model, _claim(2, "50%"), _claim(2, "60%")])
    mcp = _build()
    rows = (await mcp.call_tool("get_review_evidence", {"session_id": "s1"}))[1]["claims"]
    assert rows[0]["verification_status"] == "partially_verified"
    assert all(row["caution_reason"] == "ambiguous_id" for row in rows[1:])
    with pytest.raises(ToolError):
        await mcp.call_tool("compare_papers", {"observations": [_input(1), _input(2)]})


@pytest.mark.parametrize("change", [{"budget": "8k"}, {"split": "dev"}, {"model": "70B"}])
async def test_editorial_controls_cannot_be_overridden_in_scenario(change):
    cells = [
        {
            "review_slug": "rag-vs-graphrag-systematic-evaluation",
            "line": 280,
            "row": name,
            "column": "Temporal",
            **change,
        }
        for name in ("8B RAG, token matched", "8B Community Local")
    ]
    result = (
        await _build().call_tool("compare_papers", {"observations": cells, "mode": "scenario"})
    )[1]
    assert result["comparisons"][0]["status"] == "not_comparable"
    assert set(change).issubset(result["comparisons"][0]["mismatched"])


@respx.mock
async def test_missing_project_fields_and_multiple_matches_do_not_trigger_write():
    project = {
        "id": "p",
        "name": "project",
        "goal": "",
        "findings": "",
        "questions": "",
        "conflicts": "",
        "entries": [],
        "revision": 1,
    }
    mcp = _build(projects=True)
    get = respx.get(PROJECTS)
    for rows in (
        [project, project],
        [{**project, "entries": None}],
        [{k: v for k, v in project.items() if k != "findings"}],
    ):
        get.respond(json=rows)
        with pytest.raises(ToolError):
            await mcp.call_tool(
                "record_research_decision",
                {"project_id": "p", "revision": 1, "decision": "do not write"},
            )
    assert len(respx.calls) == 3


@pytest.mark.parametrize(
    ("metric", "expected"), [("MultiHop Overall", -0.32), ("Temporal", 13.89), ("Null", -8.97)]
)
async def test_source_columns_are_not_missing_value_placeholders(metric, expected):
    refs = [
        {
            "review_slug": "rag-vs-graphrag-systematic-evaluation",
            "line": 280,
            "row": name,
            "column": metric,
        }
        for name in ("8B RAG, token matched", "8B Community Local")
    ]
    result = (await _build().call_tool("compare_papers", {"observations": refs}))[1]
    assert result["comparisons"][0]["difference"] == expected
    assert result["observations"][0]["unit_basis"] == "source"
