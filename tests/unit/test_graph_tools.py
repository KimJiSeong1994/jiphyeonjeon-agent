"""Checks for opt-in graph tools, path direction and quote provenance."""

import json
from copy import deepcopy
from typing import Any

import httpx
import pytest
import respx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import SecretStr

from jiphyeonjeon_mcp.capability import BASELINE_CAPABILITIES, ServerCapabilities
from jiphyeonjeon_mcp.client import JiphyeonjeonClient
from jiphyeonjeon_mcp.config import Settings
from jiphyeonjeon_mcp.openapi_contract import validate_openapi_contract
from jiphyeonjeon_mcp.server import _build_offline_server
from jiphyeonjeon_mcp.tools import register_all
from tests.unit.test_openapi_contract import _fixture

ROOT = "http://backend.test"
ANCHOR = "ART000000001"
B, C = "ART000000002", "ART000000003"
KCI = "/api/search/kci-citations"
QUOTE = "Retrieval improved on this task."
ARTICLE = (
    "https://www.kci.go.kr/kciportal/ci/sereArticleSearch/ciSereArtiView.kci?"
    "sereArticleSearchBean.artiId="
)
GRAPH_RESULT = {
    "papers": [
        {"result_key": "doi:10.1111/a", "doi": "10.1111/a", "abstract": QUOTE, "title": "Sample"}
    ],
    "total": 1,
    "metadata": {
        "policy": "graph_agentic",
        "trace": [{"step": 1, "action": "search"}],
        "save_status": "not_requested",
        "answer_status": "extractive",
        "evidence": [{"location": "abstract", "paper_key": "doi:10.1111/a", "excerpt": QUOTE}],
    },
    "answer": [{"paper_key": "doi:10.1111/a", "quote": QUOTE}],
}


def _mcp(caps: frozenset[str] = frozenset({"search", "graph_agentic"})) -> FastMCP[Any]:
    mcp = FastMCP(name="graph-test")
    settings = Settings(token=SecretStr("test"), base_url=ROOT, timeout=5, verify_ssl=True)

    async def factory() -> JiphyeonjeonClient:
        return JiphyeonjeonClient(settings)

    register_all(mcp, factory, ServerCapabilities("1", caps))
    return mcp


async def _call(mcp: FastMCP[Any], name: str, args: dict[str, Any]) -> dict[str, Any]:
    result = await mcp.call_tool(name, args)
    assert isinstance(result, tuple) and isinstance(result[1], dict)
    return result[1]


def _citations() -> dict[str, Any]:
    ab = {"citing": B, "cited": ANCHOR, "how": "doi"}
    bc = {"citing": C, "cited": B, "how": "doi"}

    def article(key: str) -> dict[str, Any]:
        return {
            "kci_id": key,
            "source": "KCI",
            "url": ARTICLE + key,
            "title": "후속 연구",
            "matched_terms": [],
            "evidence": {"field": "title", "excerpt": "후속 연구"},
        }

    return {
        "status": "ok",
        "direction": "citing",
        "policy": "adaptive",
        "doi_only": True,
        "trace": [
            {"hop": n, "action": "expand_citing", "candidates": 1, "matches": 1} for n in (1, 2)
        ],
        "candidates_examined": 2,
        "seed": {"kci_id": ANCHOR, "source": "KCI", "url": ARTICLE + ANCHOR, "title": "시작점"},
        "direct": [{**article(B), "hop": 1, "path": [ab]}],
        "indirect": [{**article(C), "hop": 2, "path": [ab, bc]}],
    }


async def test_registration_fails_closed() -> None:
    names = {"trace_kci_citations", "search_graph_papers"}
    for mcp in (
        _build_offline_server(),
        _mcp(BASELINE_CAPABILITIES),
        _mcp(frozenset({"graph_agentic"})),
    ):
        assert not names.intersection(t.name for t in await mcp.list_tools())
    graph = [t for t in await _mcp().list_tools() if t.name in names]
    assert len(graph) == 2 and all(t.annotations and t.annotations.readOnlyHint for t in graph)
    assert all(t.inputSchema["additionalProperties"] is False for t in graph)


@respx.mock
async def test_read_only_requests() -> None:
    endpoint = respx.post(ROOT + KCI).respond(200, json=_citations())
    mcp = _mcp()
    result = await _call(mcp, "trace_kci_citations", {"kci_id": ANCHOR})
    assert result["indirect"][0]["kci_id"] == C
    assert json.loads(endpoint.calls.last.request.content) == {
        "kci_id": ANCHOR,
        "direction": "citing",
        "query": "",
        "limit": 5,
        "max_hops": 2,
        "doi_only": True,
    }
    deep = respx.post(ROOT + "/api/deep-search").respond(200, json=GRAPH_RESULT)
    response = await _call(mcp, "search_graph_papers", {"query": "question"})
    assert response["answer"][0]["quote"] == QUOTE
    assert json.loads(deep.calls.last.request.content) == {
        "query": "question",
        "graph_agentic": True,
        "save_papers": False,
        "max_results": 10,
    }
    assert len(respx.calls) == 2


@pytest.mark.parametrize(
    "case",
    [
        "reversed",
        "wrong_seed",
        "mixed",
        "cycle",
        "disconnected",
        "invalid_quote",
        "title",
        "too_many",
    ],
)
@respx.mock
async def test_untrusted_paths(case: str) -> None:
    data = _citations()
    row = data["indirect"][0]
    if case == "reversed":
        row["path"][1] = {"citing": B, "cited": C, "how": "doi"}
    elif case == "wrong_seed":
        data["seed"]["kci_id"] = B
    elif case == "mixed":
        row["hop"] = 1
    elif case == "cycle":
        row["path"][1]["citing"] = ANCHOR
    elif case == "disconnected":
        row["path"][1]["cited"] = ANCHOR
    elif case == "invalid_quote":
        row["evidence"]["excerpt"] = ""
    elif case == "title":
        row["path"][1]["how"] = "title"
    else:
        data["trace"].append({})
    respx.post(ROOT + KCI).respond(200, json=data)
    with pytest.raises(ToolError, match="근거"):
        await _mcp().call_tool("trace_kci_citations", {"kci_id": ANCHOR})


@pytest.mark.parametrize(
    "case",
    [
        "invented",
        "wrong_locator",
        "wrong_paper",
        "changed_abstract",
        "unnegotiated",
        "saved",
        "duplicate",
    ],
)
@respx.mock
async def test_grounding(case: str) -> None:
    data: dict[str, Any] = deepcopy(GRAPH_RESULT)
    if case == "invented":
        data["answer"][0]["quote"] = "I invented a finding."
    elif case == "wrong_locator":
        data["metadata"]["evidence"][0]["location"] = "full_text"
    elif case == "wrong_paper":
        data["answer"][0]["paper_key"] = "doi:10.1111/b"
    elif case == "changed_abstract":
        data["papers"][0]["abstract"] = ""
    elif case == "unnegotiated":
        del data["metadata"]["policy"]
    elif case == "saved":
        data["metadata"]["save_status"] = "saved"
    else:
        data["papers"] *= 2
    respx.post(ROOT + "/api/deep-search").mock(return_value=httpx.Response(200, json=data))
    with pytest.raises(ToolError, match="근거"):
        await _mcp().call_tool("search_graph_papers", {"query": "test"})


@respx.mock
async def test_invalid_input_never_calls_backend() -> None:
    mcp = _mcp()
    for fixture in (
        {"kci_id": "ART000000000"},
        {"kci_id": ANCHOR, "limit": 7},
        {"kci_id": ANCHOR, "max_hops": 3},
        {"kci_id": ANCHOR, "doi_only": "false"},
        {"kci_id": ANCHOR, "db_path": "anything"},
    ):
        with pytest.raises(ToolError):
            await mcp.call_tool("trace_kci_citations", fixture)
    for sample in (
        {"query": " "},
        {"query": "title", "max_results": 50},
        {"query": "title", "save_papers": True},
    ):
        with pytest.raises(ToolError):
            await mcp.call_tool("search_graph_papers", sample)
    assert not respx.calls


def test_optional_rest_contract() -> None:
    document = _fixture()
    assert validate_openapi_contract(document) == []
    for path, fields in (
        (KCI, ["kci_id", "direction", "query", "limit", "doi_only", "max_hops"]),
        ("/api/deep-search", ["query", "max_results", "save_papers", "graph_agentic"]),
    ):
        schema: dict[str, Any] = {"properties": {key: {} for key in fields}}
        document["paths"][path] = {
            "post": {"requestBody": {"content": {"application/json": {"schema": schema}}}}
        }
    assert validate_openapi_contract(document) == []
    del document["paths"]["/api/deep-search"]["post"]["requestBody"]
    assert "graph_agentic" in str(validate_openapi_contract(document))


@pytest.mark.parametrize(
    "case",
    [
        "seed_url",
        "paper_url",
        "wrong_source",
        "wrong_title",
        "too_long",
        "missing_terms",
        "wrong_term",
        "unrelated_term",
        "path_trace",
        "budget",
        "invalid_identifier",
    ],
)
@respx.mock
async def test_citation_source_and_keyword_guards(case: str) -> None:
    data = _citations()
    row = data["indirect"][0]
    for paper in (data["direct"][0], row):
        paper["matched_terms"] = ["후속"]
    if case == "seed_url":
        data["seed"]["url"] = ARTICLE + B
    elif case == "paper_url":
        row["url"] = "https://example.org/" + C
    elif case == "wrong_source":
        row["source"] = "external"
    elif case == "wrong_title":
        row["title"] = "다른 제목"
    elif case == "too_long":
        row["evidence"] = {"field": "abstract", "excerpt": "후속" * 161}
    elif case == "missing_terms":
        row["matched_terms"] = []
    elif case == "wrong_term":
        row["evidence"] = {"field": "title_en", "excerpt": "Other study"}
    elif case == "unrelated_term":
        row["matched_terms"] = ["연구"]
    elif case == "path_trace":
        data["trace"][1]["action"] = "expand_references"
    elif case == "budget":
        data["candidates_examined"] = 16
    else:
        row["kci_id"] = row["path"][1]["citing"] = "ART000000000"
        row["url"] = ARTICLE + row["kci_id"]
    respx.post(ROOT + KCI).respond(200, json=data)
    with pytest.raises(ToolError, match="근거"):
        await _mcp().call_tool("trace_kci_citations", {"kci_id": ANCHOR, "query": "후속"})


@respx.mock
async def test_references_and_english_excerpts_and_unavailable_index() -> None:
    data = _citations()
    data.update(direction="references", doi_only=False)
    for entry in data["trace"]:
        entry["action"] = "expand_references"
    for row, field in zip(
        data["direct"] + data["indirect"], ("title_en", "abstract_en"), strict=True
    ):
        row["matched_terms"] = ["rag", "graphrag"]
        row["evidence"] = {"field": field, "excerpt": "A GraphRAG study"}
        row["path"] = [
            {"citing": x["cited"], "cited": x["citing"], "how": "title"} for x in row["path"]
        ]
    mcp = _mcp()
    args = {"kci_id": ANCHOR, "direction": "references", "doi_only": False, "query": "RAG GraphRAG"}
    route = respx.post(ROOT + KCI).respond(200, json=data)
    result = await _call(mcp, "trace_kci_citations", args)
    assert result["direct"][0]["evidence"]["field"] == "title_en"
    data.update(
        status="unavailable", trace=[], candidates_examined=0, seed=None, direct=[], indirect=[]
    )
    route.respond(200, json=data)
    assert (await _call(mcp, "trace_kci_citations", args))["status"] == "unavailable"


def _two_hops() -> dict[str, Any]:
    data: dict[str, Any] = deepcopy(GRAPH_RESULT)
    path = [
        {
            "from": "arxiv:2601.10000",
            "to": "doi:10.1111/b",
            "relation": "CITES",
            "direction": "citing",
            "basis": "index_candidate",
        },
        {
            "from": "doi:10.1111/b",
            "to": "doi:10.1111/a",
            "relation": "SIMILAR_TO",
            "direction": "similar",
            "basis": "index_candidate",
        },
    ]
    data["metadata"]["trace"].extend(
        [{"step": 2, "action": "citing"}, {"step": 3, "action": "similar"}]
    )
    data["papers"][0].update(graph_path=path, doi="https://doi.org/10.1111/A")
    data["metadata"]["evidence"][0]["path"] = path
    return data


@pytest.mark.parametrize(
    "case",
    [
        "doi",
        "endpoint",
        "disjoint",
        "cycle",
        "basis",
        "relation",
        "length",
        "unobserved",
        "evidence_path",
        "missing_path",
        "unknown_direction",
        "bad_edge",
        "bad_trace",
        "count",
    ],
)
@respx.mock
async def test_graph_path_matches_paper_and_trace(case: str) -> None:
    data = _two_hops()
    row = data["papers"][0]
    path = row["graph_path"]
    evidence = data["metadata"]["evidence"][0]
    if case == "doi":
        row["doi"] = "10.1111/b"
    elif case == "endpoint":
        path[1]["to"] = "doi:10.1111/z"
    elif case == "disjoint":
        path[1]["from"] = "doi:10.1111/z"
    elif case == "cycle":
        path[0]["from"] = path[1]["to"]
    elif case == "basis":
        path[0]["basis"] = "verified"
    elif case == "relation":
        path[0]["relation"] = "SIMILAR_TO"
    elif case == "length":
        path.insert(0, dict(path[0], **{"from": "doi:10.1111/x", "to": path[0]["from"]}))
    elif case == "unobserved":
        data["metadata"]["trace"][1]["action"] = "references"
    elif case == "evidence_path":
        evidence["path"] = path[1:]
    elif case == "missing_path":
        row.pop("graph_path")
    elif case == "unknown_direction":
        path[0]["direction"] = "related"
    elif case == "bad_edge":
        path[0] = None
    elif case == "bad_trace":
        data["metadata"]["trace"][0] = None
    else:
        data["total"] = 2
    respx.post(ROOT + "/api/deep-search").respond(200, json=data)
    with pytest.raises(ToolError, match="근거"):
        await _mcp().call_tool("search_graph_papers", {"query": "test"})


@respx.mock
async def test_two_hop_paper_can_be_returned_after_ancestors_are_reranked_out() -> None:
    data = _two_hops()
    respx.post(ROOT + "/api/deep-search").respond(200, json=data)
    result = await _call(_mcp(), "search_graph_papers", {"query": "test", "max_results": 1})
    assert len(result["metadata"]["evidence"][0]["path"]) == 2


@pytest.mark.parametrize(
    ("identifier", "key"),
    [
        ("https://arxiv.org/pdf/2601.12345v2.pdf", "arxiv:2601.12345"),
        ("math.GT/0309136v1", "arxiv:math.gt/0309136"),
    ],
)
@respx.mock
async def test_versioned_arxiv_keys_are_checked(identifier: str, key: str) -> None:
    result: dict[str, Any] = deepcopy(GRAPH_RESULT)
    paper = result["papers"][0]
    del paper["doi"]
    paper.update(arxiv_id=identifier, result_key=key)
    result["metadata"]["evidence"][0]["paper_key"] = key
    result["answer"][0]["paper_key"] = key
    route = respx.post(ROOT + "/api/deep-search").respond(200, json=result)
    mcp = _mcp()
    assert (await _call(mcp, "search_graph_papers", {"query": "test"}))["total"] == 1
    paper["arxiv_id"] = "2601.98765"
    route.respond(200, json=result)
    with pytest.raises(ToolError, match="근거"):
        await mcp.call_tool("search_graph_papers", {"query": "test"})


def _located() -> dict[str, Any]:
    data: dict[str, Any] = deepcopy(GRAPH_RESULT)
    prefix = "📚 기존 연구의 배경입니다. "
    data["papers"][0]["abstract"] = prefix + QUOTE
    data["metadata"].update(evidence_version=2, review_reasons=[], evidence_status="abstract_only")
    data["metadata"]["evidence"][0].update(
        start=len(prefix), end=len(prefix + QUOTE), signal="unmarked", path=[]
    )
    return data


@respx.mock
async def test_v2_coordinates_and_held_evidence_roundtrip() -> None:
    data = _located()
    route = respx.post(ROOT + "/api/deep-search").respond(200, json=data)
    mcp = _mcp()
    assert (await _call(mcp, "search_graph_papers", {"query": "retrieval"}))["answer"] == data[
        "answer"
    ]
    data["answer"] = []
    data["metadata"].update(review_reasons=["negative"], answer_status="review_required")
    data["metadata"]["evidence"][0]["signal"] = "negative"
    route.respond(200, json=data)
    response = await _call(mcp, "search_graph_papers", {"query": "retrieval"})
    assert not response["answer"] and response["metadata"]["review_reasons"] == ["negative"]


@pytest.mark.parametrize(
    "problem",
    [
        "offset",
        "range",
        "bool",
        "unknown",
        "partial",
        "signal",
        "held",
        "mixed",
        "downgrade",
        "version",
        "recovery",
        "duplicate_probe",
        "status",
    ],
)
@respx.mock
async def test_v2_rejects_inconsistent_evidence(problem: str) -> None:
    data = _located()
    meta = data["metadata"]
    row = meta["evidence"][0]
    if problem == "offset":
        row["start"] -= 1
    elif problem == "range":
        row["end"] += 1
    elif problem == "bool":
        row["start"] = False
    elif problem == "unknown":
        row["signal"] = "verified"
    elif problem == "partial":
        data["answer"][0]["quote"] = QUOTE[10:]
    elif problem == "signal":
        row["signal"] = "uncertain"
    elif problem == "mixed":
        row["mixed"] = True
    elif problem == "held":
        meta["review_reasons"] = ["mixed_evidence"]
    elif problem == "downgrade":
        meta.pop("evidence_version")
    elif problem == "version":
        meta["evidence_version"] = 3
    elif problem == "recovery":
        meta["trace"][0]["recovery"] = "missing_phrase"
    elif problem == "duplicate_probe":
        meta["trace"].extend(
            [{"step": n, "action": "citing", "recovery": "missing_phrase"} for n in (2, 3)]
        )
    else:
        meta["evidence_status"] = "insufficient_evidence"
    respx.post(ROOT + "/api/deep-search").respond(200, json=data)
    with pytest.raises(ToolError, match="근거"):
        await _mcp().call_tool("search_graph_papers", {"query": "test"})


@pytest.mark.parametrize(
    ("screened", "cut"), [(65, True), (20, True), (True, False), (-1, False), (64, 1)]
)
@respx.mock
async def test_kci_refuses_bad_screening_metadata(screened: object, cut: object) -> None:
    data = {**_citations(), "screened_direct": screened, "direct_pool_truncated": cut}
    respx.post(ROOT + KCI).respond(200, json=data)
    with pytest.raises(ToolError, match="근거"):
        await _mcp().call_tool("trace_kci_citations", {"kci_id": ANCHOR})


@respx.mock
async def test_v2_stops_after_one_local_probe_and_does_not_use_conflicting_versions() -> None:
    data = _located()
    meta = data["metadata"]
    meta["stop_reason"] = "recovery_complete"
    meta["trace"].append({"step": 2, "action": "citing", "recovery": "missing_phrase"})
    route = respx.post(ROOT + "/api/deep-search").respond(200, json=data)
    mcp = _mcp()
    assert (await _call(mcp, "search_graph_papers", {"query": "retrieval"}))["answer"]
    meta["trace"].append({"step": 3, "action": "search"})
    route.respond(200, json=data)
    with pytest.raises(ToolError, match="근거"):
        await mcp.call_tool("search_graph_papers", {"query": "retrieval"})
    meta["trace"].pop()
    data["papers"][0]["edition_conflict"] = True
    route.respond(200, json=data)
    with pytest.raises(ToolError, match="근거"):
        await mcp.call_tool("search_graph_papers", {"query": "retrieval"})
