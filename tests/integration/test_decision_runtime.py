"""Opt-in local Uvicorn + MCP stdio test. Never uses a running service or personal data."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

BACKEND = os.getenv("JH_TEST_BACKEND")
ROOT = Path(__file__).resolve().parents[2]
PACKAGE = Path(os.environ.get("JH_TEST_WHEEL", ROOT / "src")).resolve()
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not BACKEND, reason="Set JH_TEST_BACKEND"),
]


@asynccontextmanager
async def _stdio(folder, url, token):
    parameters = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-m", "jiphyeonjeon_mcp"],
        cwd=folder,
        env={
            "PYTHONPATH": str(PACKAGE),
            "JIPHYEONJEON_BASE_URL": url,
            "JIPHYEONJEON_TOKEN": token,
            "JIPHYEONJEON_AUTO_UPDATE_CHECK": "0",
            "JIPHYEONJEON_USAGE_TELEMETRY": "0",
            "NO_PROXY": "127.0.0.1",
        },
    )
    async with stdio_client(parameters) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield session


async def _call(session, tool, **arguments):
    response = await session.call_tool(tool, arguments)
    assert not response.isError, (tool, response.content)
    assert response.structuredContent is not None
    return response.structuredContent


async def _exercise_catalog(client):
    """Check every annotated pair through the SDK, with no in-process access to the index."""
    from decimal import Decimal

    offset = 0
    seen = set()
    tables = groups = pairs = 0
    while offset is not None:
        page = await _call(
            client,
            "search_review_knowledge",
            query="*",
            evidence_only=True,
            limit=10,
            offset=offset,
        )
        for post in page["results"]:
            assert post["slug"] not in seen
            seen.add(post["slug"])
            for card in post["tables"]:
                detail = await _call(
                    client,
                    "search_review_knowledge",
                    query=post["slug"],
                    table_line=card["line"],
                    evidence_only=True,
                )
                tables += 1
                matrix = {
                    r[0]: dict(zip(detail["header"][1:], r[1:], strict=True))
                    for r in detail["rows"]
                }
                for check in detail["checks"]:
                    groups += 1
                    coords = []
                    values = []
                    for member in check["members"]:
                        row = check.get("row", member)
                        column = check.get("column", member)
                        coords.append(
                            {
                                "review_slug": post["slug"],
                                "review_blob": post["blob"],
                                "line": card["line"],
                                "row": row,
                                "column": column,
                            }
                        )
                        raw = matrix[row][column].removesuffix("%").removesuffix("달러")
                        if "component" in check:
                            index = check["component_index"]
                            assert check["component_order"][index] == check["component"]
                            coords[-1]["component"] = check["component"]
                            raw = raw.split("/")[index].strip()
                        if check.get("statistic"):
                            assert "±" in raw
                            raw, spread = raw.split("±")
                            assert Decimal(spread) == Decimal(
                                check["summaries"][member]["dispersion"]
                            )
                        values.append(Decimal(raw))
                    for i, first in enumerate(coords[:-1]):
                        for j in range(i + 1, len(coords), 7):
                            result = await _call(
                                client,
                                "compare_papers",
                                observations=[first, *coords[j : j + 7]],
                                direction=check["direction"],
                                statistic=check.get("statistic", {}).get("center"),
                            )
                            label = check["members"][i]
                            if "row_labels" in check:
                                label = " · ".join(check["row_labels"][label].values())
                            assert result["experiment"]["baseline"] == label
                            assert len(result["comparisons"]) == len(values[j : j + 7])
                            for b, score in zip(
                                result["comparisons"], values[j : j + 7], strict=True
                            ):
                                pairs += 1
                                assert b["status"] == "conditional"
                                assert b["difference"] == float(score - values[i])
                                assert b["improvement"] == b["difference"] * (
                                    1 if check["direction"] == "higher" else -1
                                )
        offset = page["next_offset"]
    assert len(seen) == page["checked_reviews"] and pairs >= 1732
    print(
        f"PASS: stdio catalog {len(seen)} reviews, {tables} tables, {groups} groups, {pairs} pairs"
    )

    offset = 0
    unmeasured = set()
    while offset is not None:
        page = await _call(
            client,
            "search_review_knowledge",
            query="*",
            outcome="no_addressable_table",
            passage_kind="all",
            offset=offset,
            limit=10,
        )
        for post in page["results"]:
            assert not post["tables"] and post["passages"]
            assert all(
                p["grade"] == "editorial_excerpt" and p["line"] > 0 for p in post["passages"]
            )
            unmeasured.add(post["slug"])
        offset = page["next_offset"]
    assert len(unmeasured) == page["matches"] > 0 and unmeasured.isdisjoint(seen)
    print(f"PASS: stdio passages for all {len(unmeasured)} reviews without addressable tables")

    cells = [
        dict(review_slug="gfm-rag", line=58, row=row, column="HotpotQA", component=metric)
        for row, metric in (("ColBERTv2", "R@2"), ("GFM-RAG (한 번 검색)", "R@5"))
    ]
    mixed = await _call(client, "compare_papers", observations=cells)
    assert "difference" not in mixed["comparisons"][0]
    assert "metric" in mixed["comparisons"][0]["mismatched"]


WORKSPACE_TOOLS = {"get_project_workspace", "query_project_evidence", "save_project_evidence"}
AGENT_TOOLS = {"get_project_proposals", "propose_project_experiment"}
RUN_TOOLS = {"get_project_experiments"}
BENCHMARK_TOOLS = {"get_project_benchmarks"}
LOGIC_TOOLS = {"check_project_argument"}
WORKFLOW_TOOLS = {"plan_project_research"}
GRAPH_TOOLS = {"trace_kci_citations", "search_graph_papers"}
MANUSCRIPT_TOOLS = {
    "get_project_manuscript",
    "read_manuscript_pages",
    "get_review_rubric",
    "save_project_manuscript",
    "save_manuscript_review",
}


async def _exercise_workspace(api, token, author, reader, pid, sid, has_workflow):
    """Real stdio → HTTP → owner-bound evidence, and a web selection preserved on MCP edits."""
    project = {"project_id": pid}
    read = "get_project_workspace"
    ask = "query_project_evidence"
    save = "save_project_evidence"
    path = f"/api/me/research-projects/{pid}/workspace"
    headers = {"Authorization": f"Bearer {token}"}
    initial = await _call(author, read, **project)
    assert initial["revision"] == 0 and initial["cards"] == []
    source = {"kind": "review", "id": sid}
    question = {**project, "question": "Compare baseline and candidate Recall", "sources": [source]}
    result = await _call(author, ask, **question)
    found = result["sources"][0]
    assert found["status"] == "ready" and found["id"] == sid
    cells = {p["row"]: p for p in found["passages"] if p["type"] == "table_cell"}
    assert cells["Baseline"]["value"] == "72.50%"
    assert cells["Candidate"]["value"] == "74.25%"
    assert all(p["page"] == 2 and p["verification_status"] == "verified" for p in cells.values())
    refs = [{**source, "key": cells[name]["key"]} for name in ("Baseline", "Candidate")]
    if has_workflow:
        question_scope = {**project, "goal": "Recall", "project_revision": 1, "revision": 0}
        workflow = "plan_project_research"
        unknown = await _call(author, workflow, **question_scope)
        assert unknown["status"] == "blocked" and unknown["action"] == "none"
        search = await _call(author, workflow, **question_scope, sources=[source])
        assert search["action"] == "pin" and search["external_calls"] == 0
        assert {e["key"] for e in search["evidence"]} == {e["key"] for e in refs}
        assert "74.25%" not in json.dumps(search)
        assert (await reader.call_tool(workflow, question_scope)).isError
        assert (await _call(author, read, **project)) == initial
    cards = [{**ref, "note": f"Private note {i}"} for i, ref in enumerate(refs)]
    plan = {
        "hypothesis": "Recall should improve",
        "baseline": "Baseline",
        "controls": "8B, 8k",
        "success_criteria": "Gain at least 1.5 pp",
    }
    decision = {"status": "proposed", "text": "Reproduce privately", "evidence": refs}
    addition = {
        **project,
        "confirm": True,
        "revision": 0,
        "cards": cards,
        **plan,
        "decision": decision,
    }
    receipt = await _call(author, save, **addition)
    assert receipt == {**project, "revision": 1, "card_count": 2, "decision_count": 1}
    summary = await _call(author, read, **project)
    assert summary["revision"] == 1 and all(c["available"] for c in summary["cards"])
    if has_workflow:
        arguments = {
            **question_scope,
            "revision": 1,
            "source_keys": [r["key"] for r in refs],
            "direction": "higher",
            "minimum_gain": "1.5",
            "include_details": True,
        }
        checked = await _call(author, workflow, **arguments)
        assert checked["status"] == "ready" and checked["action"] == "propose"
        assert [e["key"] for e in checked["evidence"]] == arguments["source_keys"]
        assert checked["comparison"]["status"] == "conditional"
        assert (await author.call_tool(workflow, question_scope)).isError
        assert (await _call(author, read, **project)) == summary
        assert (await _call(author, "get_project_proposals", **project))["proposals"] == []
        print(
            "PASS: stdio research plan, blocked scope, evidence order, no writes, owner + revision"
        )
    for hidden in ("Private note", "Reproduce privately", "74.25%", "8B, 8k"):
        assert hidden not in json.dumps(summary)

    # A web PUT explicitly orders the comparison. An older revision must now fail,
    # and a current workspace edit must preserve that order and the original decision.
    selected = [ref["key"] for ref in reversed(refs)]
    web = await api.put(
        path + "?revision=1",
        headers=headers,
        json={**plan, "document_ids": [], "cards": cards, "comparison": selected},
    )
    assert web.status_code == 200 and web.json()["revision"] == 2
    edit = {**project, "confirm": True, "revision": 1, "controls": "Recheck costs"}
    assert (await author.call_tool(save, edit)).isError
    for name, args in [(read, project), (ask, question), (save, {**edit, "revision": 2})]:
        denied = await reader.call_tool(name, args)
        assert denied.isError and "Private note" not in str(denied.content)
    assert (await _call(author, save, **{**edit, "revision": 2}))["revision"] == 3
    detail = await _call(author, read, **project, include_excerpts=True)
    assert detail["revision"] == 3 and detail["controls"] == "Recheck costs"
    assert detail["comparison"] == selected
    assert [card["note"] for card in detail["cards"]] == ["Private note 0", "Private note 1"]
    assert detail["cards"][1]["passage"] == cells["Candidate"]
    saved = detail["decisions"]
    assert len(saved) == 1 and saved[0]["created_at"] and saved[0]["plan"] == plan
    assert all(saved[0][key] == value for key, value in decision.items())
    assert (await api.get(path, headers=headers)).json() == detail
    assert (await _call(author, "get_research_project", **project))["revision"] == 1
    print("PASS: stdio project evidence, note, decision snapshot, account and revision isolation")


async def _exercise_web_experiment(api, token, author, pid):
    """A web-owned run survives an unrelated MCP edit and freezes on an explicit decision."""
    root = f"/api/me/research-projects/{pid}/workspace"
    headers = {"Authorization": f"Bearer {token}"}
    get = "get_project_workspace"
    project = {"project_id": pid}
    initial = await _call(author, get, **project, include_excerpts=True)
    refs = [{k: row[k] for k in ("kind", "id", "key")} for row in initial["cards"]]
    experiment = {
        "candidate": "Web-only run B",
        "metric": "Recall",
        "unit": "%",
        "direction": "higher",
        "minimum_gain": "1.50",
        "repetitions": 2,
        "runs": [{"baseline": "66.10", "candidate": "68.245"}],
        "source_keys": [r["key"] for r in refs],
    }
    payload = {
        **{k: initial[k] for k in ("hypothesis", "baseline", "controls", "success_criteria")},
        "document_ids": [],
        "cards": [
            {**ref, "note": c["note"]} for ref, c in zip(refs, initial["cards"], strict=True)
        ],
        "experiment": experiment,
    }
    updated = await api.put(
        root, headers=headers, params={"revision": initial["revision"]}, json=payload
    )
    updated.raise_for_status()
    state = await _call(author, get, **project, include_excerpts=True)
    assert state["experiment"] == experiment
    assert "experiment" not in state["decisions"][0]
    save = "save_project_evidence"
    change = await _call(
        author,
        save,
        **project,
        revision=state["revision"],
        confirm=True,
        controls="Confirm cost and latency",
    )
    decision = {"status": "deferred", "text": "Wait for the second run", "evidence": refs}
    await _call(
        author, save, **project, revision=change["revision"], confirm=True, decision=decision
    )
    full = await _call(author, get, **project, include_excerpts=True)
    assert full["experiment"] == full["decisions"][-1]["experiment"] == experiment
    assert full["decisions"][-1]["plan"]["controls"] == "Confirm cost and latency"
    assert full["decisions"][:-1] == initial["decisions"]
    assert full == (await api.get(root, headers=headers)).json()
    metadata = await _call(author, get, **project)
    assert not any(s in json.dumps(metadata) for s in ("experiment", "Web-only run B", "68.245"))
    print("PASS: web experiment, private MCP read, edit without replay and decision snapshot")


async def _exercise_proposals(api, token, author, reader, pid):
    """The SDK can propose but cannot approve, mutate the notebook or read another account."""
    project = {"project_id": pid}
    read = "get_project_workspace"
    listing = "get_project_proposals"
    propose = "propose_project_experiment"
    before = await _call(author, read, **project, include_excerpts=True)
    keys = [card["key"] for card in before["cards"]]
    goal = "Private Recall replication"
    request = {
        **project,
        "source_keys": keys,
        "revision": before["revision"],
        "confirm": True,
        "goal": goal,
        "direction": "higher",
        "minimum_gain": "1.5",
    }
    assert (await author.call_tool(propose, {**request, "revision": 0})).isError
    for name, args in [(listing, project), (propose, request)]:
        denied = await reader.call_tool(name, args)
        assert denied.isError and goal not in str(denied.content)
    assert (await _call(author, listing, **project))["proposals"] == []
    draft = await _call(author, propose, **request)
    assert draft["status"] == "pending" and draft["details"]["advice"]["mode"] == "rules"
    assert draft["details"]["pair"]["delta"] == "+1.75%p"
    assert draft["details"]["plan"]["experiment"]["runs"] == []
    assert draft["details"]["source_keys"] == keys
    metadata = (await _call(author, listing, **project))["proposals"]
    assert metadata == [{k: v for k, v in draft.items() if k != "details"}]
    assert goal not in json.dumps(metadata)
    assert (await _call(author, listing, **project, include_details=True))["proposals"] == [draft]
    assert (await _call(author, read, **project, include_excerpts=True)) == before
    # Only the web API accepts files and approvals. Neither the raw answers nor a
    # new decision may appear in the notebook while a replay awaits approval.
    url = f"/api/me/research-projects/{pid}/workspace/agent"
    headers = {"Authorization": f"Bearer {token}"}
    common = "query_id,dataset_version,split,"
    res = await api.post(
        url + "/replay",
        headers=headers,
        json={
            "revision": before["revision"],
            "baseline": "RAG",
            "candidate": "Graph",
            "reference": common + "question_type,reference\nq1,pilot,test,Null,sensitive-target",
            "predictions": common + "baseline,candidate\nq1,pilot,test,wrong,sensitive-target",
            "minimum_gain": "1",
            "max_null_drop": "0",
            "max_latency_increase": "10",
        },
    )
    res.raise_for_status()
    preview = res.json()
    assert preview["details"]["result"]["verdict"] == "pending"
    assert (await _call(author, read, **project, include_excerpts=True)) == before
    metadata = (await _call(author, listing, **project))["proposals"]
    assert all("details" not in item for item in metadata)
    assert {item["kind"] for item in metadata} == {"replay", "review"}
    full = (await _call(author, listing, **project, include_details=True))["proposals"]
    assert preview in full and "sensitive-target" not in json.dumps(full)
    approved = await api.post(
        url + "/" + preview["id"] + "/approve",
        headers=headers,
        json={"revision": before["revision"], "confirm": True},
    )
    approved.raise_for_status()
    after = await _call(author, read, **project, include_excerpts=True)
    assert after["revision"] == before["revision"] + 1
    assert after["experiment"] == before["experiment"]
    assert after["decisions"][-1]["status"] == "experiment_result"
    assert "sensitive-target" not in json.dumps(after)
    print("PASS: private replay, no raw answers, web-only approval and original runs preserved")
    print("PASS: source-bound proposal, isolated preview, private inventory and no automatic edits")


async def _exercise_experiments(api, token, author, reader, pid):
    """Create a draft via the web API, then verify both read scopes over real stdio."""
    name = "get_project_experiments"
    assert (await _call(author, name, project_id=pid)) == {"runs": []}
    url = f"/api/me/research-projects/{pid}/workspace/agent/runs"
    body = {
        "revision": 0,
        "reference": (
            "query_id,dataset_version,split,question_type,reference\n"
            "private-1,v1,explore,Null,NO_ANSWER\nprivate-2,v1,explore,Temporal,private-gold\n"
            "private-3,v1,confirm,Null,NO_ANSWER\nprivate-4,v1,confirm,Temporal,private-gold\n"
        ),
        "predictions": (
            "query_id,dataset_version,split,baseline,candidate,route_score,"
            "baseline_ms,candidate_ms,router_ms\n"
            "private-1,v1,explore,NO_ANSWER,wrong,0.1,100,90,1\n"
            "private-2,v1,explore,wrong,private-gold,0.8,100,90,1\n"
            "private-3,v1,confirm,NO_ANSWER,wrong,0.2,100,90,1\n"
            "private-4,v1,confirm,wrong,private-gold,0.9,100,90,1\n"
        ),
        "program": {
            "title": "private routing trial",
            "baseline": "A",
            "candidate": "B",
            "model_version": "M1",
            "router_version": "R1",
            "thresholds": ["0.4", "0.7"],
            "minimum_gain": "1",
            "max_null_drop": "1",
            "max_latency_increase": "10",
            "max_candidates": 2,
            "patience": 2,
            "max_evaluations": 10,
            "max_seconds": 120,
            "strategy": "adaptive",
        },
    }
    response = await api.post(url, headers={"Authorization": f"Bearer {token}"}, json=body)
    response.raise_for_status()
    draft = response.json()
    assert draft["status"] == "draft"
    metadata = await _call(author, name, project_id=pid)
    assert metadata == {"runs": [{k: v for k, v in draft.items() if k != "details"}]}
    detail = await _call(author, name, project_id=pid, include_details=True)
    assert detail == {"runs": [draft]}
    assert draft["details"]["program"]["title"] == body["program"]["title"]
    assert "private-gold" not in json.dumps(detail) and "private-1" not in json.dumps(detail)
    denied = await reader.call_tool(name, {"project_id": pid, "include_details": True})
    assert denied.isError and body["program"]["title"] not in str(denied.content)
    print("PASS: private experiment monitoring, explicit details and cross-account isolation")


async def _exercise_benchmarks(api, token, author, reader, pid):
    """Only the isolated web client creates the local benchmark. MCP may observe its status."""
    name = "get_project_benchmarks"
    assert await _call(author, name, project_id=pid) == {"benchmarks": []}
    path = f"/api/me/research-projects/{pid}/workspace/agent/benchmarks"
    body = {
        "revision": 0,
        "corpus": "doc_id,text\nd1,private-alpine mountain\nd2,private-ocean wave",
        "queries": "query_id,query,expected_id,route_score\n"
        "bench-a,mountain,d1,0.8\nbench-b,wave,d2,0.9",
        "program": {
            "title": "private validation title",
            "mode": "tfidf",
            "top_k": 2,
            "threshold": "0.6",
            "minimum_gain": "1",
            "max_latency_increase": "30",
            "max_seconds": 60,
        },
    }
    headers = {"Authorization": f"Bearer {token}"}
    quote = await api.post(path + "/quote", headers=headers, json=body)
    quote.raise_for_status()
    assert quote.json()["budget"]["max_calls"] == 0
    start = await api.post(
        path + "/start",
        headers=headers,
        json={**body, "quote_id": quote.json()["quote_id"], "confirm": True},
    )
    start.raise_for_status()
    async with asyncio.timeout(65):
        while True:
            result = await _call(author, name, project_id=pid)
            assert set(result) == {"benchmarks"} and len(result["benchmarks"]) == 1
            benchmark = result["benchmarks"][0]
            assert set(benchmark) == {"id", "status", "revision", "created_at", "updated_at"}
            assert benchmark["id"] == start.json()["id"]
            if benchmark["status"] != "running":
                break
            await asyncio.sleep(0.2)
    assert benchmark["status"] == "completed"
    details = await _call(author, name, project_id=pid, include_details=True)
    assert set(details) == {"benchmarks"} and len(details["benchmarks"]) == 1
    assert "private-alpine" not in json.dumps(details) and "bench-a" not in json.dumps(details)
    receipt = details["benchmarks"][0]["details"]
    assert receipt["program"]["title"] == body["program"]["title"]
    result = receipt["result"]
    assert result["count"] == receipt["completed_pairs"] == 2
    assert result["baseline_correct"] == result["candidate_correct"] == 2
    assert result["wins"] == result["losses"] == 0 and result["p_value"] == 1
    assert result["verdict"] != "supported"
    if "audit" in result:
        audit = result["audit"]
        assert audit["by_outcome"] == {"both": 2, "win": 0, "loss": 0, "neither": 0}
        assert audit["retrieved"] + audit["missed_shortlist"] == 2
        assert "rows" not in audit and "queries" not in details
    denied = await reader.call_tool(name, {"project_id": pid, "include_details": True})
    assert denied.isError and body["program"]["title"] not in str(denied.content)
    print("PASS: local measured retrieval and private read-only benchmark discovery")
    return benchmark["id"]


async def _exercise_logic(author, reader, pid, benchmark_id):
    name = "check_project_argument"
    request = {
        "project_id": pid,
        "revision": 0,
        "title": "private logic check",
        "labels": {"A": "private premise", "B": "private claim"},
        "premises": ["A", "A -> B"],
        "conclusion": "B",
    }
    before = await _call(author, "get_project_workspace", project_id=pid)
    for statements, status in [
        (["A", "A -> B"], "entailed"),
        (["!B"], "refuted"),
        (["A"], "undetermined"),
        (["A", "!A"], "inconsistent"),
    ]:
        answer = await _call(author, name, **{**request, "premises": statements})
        assert answer["status"] == status and "source" not in answer
        assert answer["lean_status"] == (
            "verified" if os.getenv("JH_TEST_LEAN_BIN") else "unavailable"
        )
        if status == "undetermined":
            assert answer["witness"]["B"] and not answer["counterexample"]["B"]
    if benchmark_id:
        # Our paired fixture got no additional answers correct. Its one-point target fails.
        bound = await _call(
            author,
            name,
            **{
                **request,
                "benchmark_id": benchmark_id,
                "labels": {},
                "premises": [],
                "conclusion": "A",
            },
        )
        assert bound["status"] == "refuted" and not bound["counterexample"]["A"]
        assert len(bound["facts"]) in (4, 5) and "source" not in bound
        assert bound["lean_status"] == (
            "verified" if os.getenv("JH_TEST_LEAN_BIN") else "unavailable"
        )
    denied = await reader.call_tool(name, request)
    assert denied.isError and "private" not in str(denied.content)
    stale = await author.call_tool(name, {**request, "revision": 1})
    assert stale.isError and "private" not in str(stale.content)
    assert (await author.call_tool(name, {**request, "source": "private"})).isError
    assert await _call(author, "get_project_workspace", project_id=pid) == before
    print(
        "PASS: read-only formal review with four statuses, owner isolation and Lean",
        answer["lean_status"],
    )


async def _exercise(tmp_path, port, sid, password, python):
    url = f"http://127.0.0.1:{port}"
    async with httpx.AsyncClient(
        base_url=url, trust_env=False, transport=httpx.AsyncHTTPTransport(retries=3)
    ) as api:
        tokens = []
        for name in ("author", "reader"):
            login = await api.post("/api/auth/login", json={"username": name, "password": password})
            login.raise_for_status()
            tokens.append(login.json()["access_token"])
        version = await api.get("/api/version")
        version.raise_for_status()
        capabilities = set(version.json()["capabilities"])
        has_workspace = {"project_evidence", "research_projects"} <= capabilities
        has_agent = has_workspace and "research_agent" in capabilities
        has_runs = has_agent and "research_search" in capabilities
        has_benchmarks = has_runs and "research_validation" in capabilities
        has_logic = has_agent and "research_logic" in capabilities
        has_workflow = has_agent and "research_workflow" in capabilities
        has_graph = {"search", "graph_agentic"} <= capabilities
        has_manuscript = {"research_projects", "research_manuscript"} <= capabilities
        if os.getenv("JH_TEST_CODEX") == "1":
            from tests.integration.codex_runtime import exercise_codex

            await exercise_codex(
                tmp_path,
                url,
                tokens[0],
                sid,
                has_workspace,
                has_agent,
                has_runs,
                has_benchmarks,
                has_logic,
                has_workflow,
                has_graph,
                has_manuscript,
            )
        async with (
            _stdio(tmp_path, url, tokens[0]) as author,
            _stdio(tmp_path, url, tokens[1]) as reader,
        ):
            tools = {t.name for t in (await author.list_tools()).tools}
            assert (
                len(
                    tools
                    - WORKSPACE_TOOLS
                    - AGENT_TOOLS
                    - RUN_TOOLS
                    - BENCHMARK_TOOLS
                    - LOGIC_TOOLS
                    - WORKFLOW_TOOLS
                    - GRAPH_TOOLS
                    - MANUSCRIPT_TOOLS
                )
                == 19
            )
            assert tools & WORKFLOW_TOOLS == (WORKFLOW_TOOLS if has_workflow else set())
            assert tools & MANUSCRIPT_TOOLS == (MANUSCRIPT_TOOLS if has_manuscript else set())
            assert tools & GRAPH_TOOLS == (GRAPH_TOOLS if has_graph else set())
            assert tools & LOGIC_TOOLS == (LOGIC_TOOLS if has_logic else set())
            assert tools & BENCHMARK_TOOLS == (BENCHMARK_TOOLS if has_benchmarks else set())
            assert tools & RUN_TOOLS == (RUN_TOOLS if has_runs else set())
            assert tools & AGENT_TOOLS == (AGENT_TOOLS if has_agent else set())
            assert tools & WORKSPACE_TOOLS == (WORKSPACE_TOOLS if has_workspace else set())
            report = await _call(author, "get_review_report", session_id=sid)
            brief = report["answer_brief"]
            assert brief["counts"] == {"metrics": 2, "comparisons": 0, "cautions": 1}, brief
            assert brief["cautions"][0]["verification_status"] == "contradicted"
            first = await _call(author, "get_review_evidence", session_id=sid, limit=1)
            assert first["total"] == 3 and first["next_offset"] == 1
            assert first["claims"][0]["evidence_source"]["page"] == 2
            assert first["claims"][0]["applies_only_to"]["model"] == "8B"
            assert (
                "Candidate"
                in (await _call(author, "get_review_evidence", session_id=sid, offset=1, limit=1))[
                    "claims"
                ][0]["text"]
            )
            rows = [
                {
                    "session_id": sid,
                    "claim_id": c["id"],
                    "dataset": "local",
                    "split": "test",
                    "model": "8B",
                    "budget": "8k",
                    "protocol": "Recall @ 10",
                }
                for c in brief["metrics"]
            ]
            table = await _call(
                author, "compare_papers", observations=rows, direction="higher", minimum_gain=1.5
            )
            assert table["comparisons"][0]["difference"] == 1.75
            assert table["comparisons"][0]["meets_declared_threshold"] is True
            rows[1]["budget"] = "4k"
            blocked = await _call(author, "compare_papers", observations=rows)
            assert "difference" not in blocked["comparisons"][0]
            index = await _call(author, "search_review_knowledge", query="2502.11371v3")
            assert index["results"][0]["slug"] == "rag-vs-graphrag-systematic-evaluation"
            slug = index["results"][0]["slug"]
            items = [
                {"review_slug": slug, "line": 280, "row": r, "column": "MultiHop Overall"}
                for r in ("8B RAG, token matched", "8B Community Local", "70B Community Local")
            ]
            editorial = await _call(
                author, "compare_papers", observations=items, direction="higher"
            )
            assert editorial["comparisons"][0]["difference"] == -0.32
            assert "difference" not in editorial["comparisons"][1]
            assert "model" in editorial["comparisons"][1]["mismatched"]
            for item in items[:2]:
                item["column"] = "Temporal"
            temporal = await _call(author, "compare_papers", observations=items[:2])
            assert temporal["comparisons"][0]["difference"] == 13.89
            for item in items[:2]:
                item["column"] = "Null"
            abstain = await _call(author, "compare_papers", observations=items[:2])
            assert abstain["comparisons"][0]["difference"] == -8.97
            await _exercise_catalog(author)
            created = await _call(
                author,
                "record_research_decision",
                name="Private pilot",
                goal="Reduce cost",
                decision="Compare again",
                review_ids=[sid],
            )
            pid = created["id"]
            assert created["revision"] == 1
            benchmark_id = None
            if has_benchmarks:
                benchmark_id = await _exercise_benchmarks(api, tokens[0], author, reader, pid)
            if has_logic:
                await _exercise_logic(author, reader, pid, benchmark_id)
            if has_runs:
                await _exercise_experiments(api, tokens[0], author, reader, pid)
            if has_workspace:
                await _exercise_workspace(api, tokens[0], author, reader, pid, sid, has_workflow)
            assert (await _call(reader, "get_research_project"))["projects"] == []
            for name, inputs in [
                ("get_research_project", {"project_id": pid}),
                ("get_review_evidence", {"session_id": sid}),
                (
                    "record_research_decision",
                    {"name": "draft", "goal": "evaluate", "decision": "link", "review_ids": [sid]},
                ),
            ]:
                denied = await reader.call_tool(name, inputs)
                assert denied.isError
            assert (await _call(reader, "get_research_project"))["projects"] == []
            async with _stdio(tmp_path, url, tokens[0]) as second:
                responses = await asyncio.gather(
                    *[
                        client.call_tool(
                            "record_research_decision",
                            {"project_id": pid, "revision": 1, "decision": choice},
                        )
                        for client, choice in ((author, "trial-A"), (second, "trial-B"))
                    ]
                )
                assert sum(r.isError for r in responses) == 1
                final = await _call(second, "get_research_project", project_id=pid)
                assert final["revision"] == 2 and final["findings"].count("trial-") == 1
                assert final["entries"] == [{"kind": "reviews", "id": sid}]
                winner = next(r.structuredContent for r in responses if not r.isError)
                assert winner["updated_at"] == final["updated_at"]
            if os.getenv("JH_TEST_BROWSER") == "1":
                child = await asyncio.create_subprocess_exec(
                    str(python),
                    "-B",
                    str(Path(__file__).with_name("decision_browser.py")),
                    cwd=tmp_path,
                    stdin=asyncio.subprocess.PIPE,
                )
                try:
                    await child.communicate(
                        json.dumps([port, sid, tokens[0], has_workspace]).encode()
                    )
                    assert child.returncode == 0
                finally:
                    if child.returncode is None:
                        child.terminate()
                        await child.wait()
            if has_workspace:
                schema = (await api.get("/openapi.json")).json()
                if "experiment" in schema["components"]["schemas"]["Notebook"]["properties"]:
                    await _exercise_web_experiment(api, tokens[0], author, pid)
            if has_agent:
                await _exercise_proposals(api, tokens[0], author, reader, pid)
            print(
                f"PASS: {len(tools)} tools, 2 logins, PDF evidence, guarded comparison, "
                "offline index, account isolation, concurrent writers and read-back"
            )


@pytest.fixture
def local_backend(tmp_path, request):
    backend = Path(BACKEND).resolve()
    python = Path(os.environ.get("JH_BACKEND_PYTHON", backend / ".venv/bin/python")).absolute()
    if "JH_TEST_WHEEL" in os.environ:
        assert PACKAGE.suffix == ".whl" and PACKAGE.is_file()
    password = secrets.token_urlsafe(24)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "PYTHONPATH": str(backend),
        "DATA_DIR": str(tmp_path / "data"),
        "PYTHON_DOTENV_DISABLED": "1",
        "JWT_SECRET": secrets.token_urlsafe(48),
        "INDEXNOW_ENABLED": "false",
        "JH_TEST_BROWSER": os.getenv("JH_TEST_BROWSER", "0"),
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
    }
    if binary := os.getenv("JH_TEST_LEAN_BIN"):
        env["RESEARCH_LEAN_BIN"] = binary
    if getattr(request, "param", None) == "graph":
        env["JH_GRAPH_AGENTIC_RAG"] = "1"
    with (tmp_path / "server.log").open("w") as log:
        proc = subprocess.Popen(
            [str(python), "-B", str(Path(__file__).with_name("decision_server.py"))],
            cwd=tmp_path,
            env=env,
            stdout=log,
            stderr=log,
            stdin=subprocess.PIPE,
        )
        try:
            proc.stdin.write(password.encode() + b"\n")
            proc.stdin.close()
            yield proc, password, python
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


async def test_decision_runtime(tmp_path, local_backend):
    proc, password, python = local_backend
    ready = tmp_path / "ready.json"
    async with asyncio.timeout(80):
        while not ready.exists():
            if proc.poll() is not None:
                pytest.fail((tmp_path / "server.log").read_text()[-2000:])
            await asyncio.sleep(0.1)
        startup = json.loads(ready.read_text())
        await _exercise(tmp_path, startup["port"], startup["session"], password, python)
