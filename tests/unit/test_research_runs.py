"""A project run list is private, status-only by default and never actionable via MCP."""

import json

import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.server import _build_offline_server
from tests.unit.test_project_workspace import BASE, CAPS, build

NAME = "get_project_experiments"
REQUIRED = {*CAPS, "research_agent", "research_search"}
URL = BASE + "/agent/runs"
PROJECT = {"project_id": "project1"}
RUN = {
    "id": "run-id",
    "status": "completed",
    "revision": 2,
    "created_at": "2027-01-01T12:00:00+00:00",
    "updated_at": "2027-01-01T12:05:00+00:00",
    "details": {
        "program": {"title": "private hypothesis"},
        "trials": [{"threshold": "0.65", "delta": "+1%p"}],
        "confirmation": {"verdict": "missed", "reason": "private guardrail"},
    },
}


@pytest.mark.parametrize(
    ("extra", "count"),
    [
        (set(), 19),
        ({"project_evidence"}, 22),
        ({"project_evidence", "research_agent"}, 24),
        ({"project_evidence", "research_agent", "research_search"}, 25),
    ],
)
async def test_negotiated_tool_counts_for_prior_and_current_servers(extra, count):
    base = {
        "search",
        "papers",
        "deep_review",
        "bookmarks",
        "curriculum",
        "explore",
        "autofigure",
        "blog",
        "recommendations",
        "research_projects",
    }
    names = {tool.name for tool in await build(base | extra).list_tools()}
    assert len(names) == count
    assert (NAME in names) == (count == 25)


async def test_experiment_monitor_is_the_only_new_tool_and_requires_the_full_capability_set():
    for server in (_build_offline_server(), *(build(REQUIRED - {c}) for c in REQUIRED)):
        assert NAME not in {tool.name for tool in await server.list_tools()}
    older = {tool.name for tool in await build(REQUIRED - {"research_search"}).list_tools()}
    tools = {tool.name: tool for tool in await build(REQUIRED).list_tools()}
    assert set(tools) - older == {NAME}
    assert tools[NAME].annotations.readOnlyHint is True
    schema = tools[NAME].inputSchema
    assert schema["additionalProperties"] is False
    assert set(schema["properties"]) == {"project_id", "include_details"}
    assert schema["properties"]["include_details"]["default"] is False


@respx.mock
async def test_metadata_does_not_disclose_goals_thresholds_or_confirmation_scores():
    statuses = ["draft", "queued", "running", "paused", "completed", "stopped", "failed", "expired"]
    runs = [{**RUN, "id": f"run-{i}", "status": s} for i, s in enumerate(statuses)]
    route = respx.get(URL).respond(json={"runs": runs})
    mcp = build(REQUIRED)
    for args in (PROJECT, {**PROJECT, "include_details": False}):
        result = (await mcp.call_tool(NAME, args))[1]
        assert result == {"runs": [{k: v for k, v in r.items() if k != "details"} for r in runs]}
        assert "private" not in json.dumps(result)
    assert (await mcp.call_tool(NAME, {**PROJECT, "include_details": True}))[1] == {"runs": runs}
    assert len(respx.calls) == route.call_count == 3
    assert all(not c.request.content and not c.request.url.params for c in route.calls)
    route.respond(json={"runs": []})
    assert (await mcp.call_tool(NAME, PROJECT))[1] == {"runs": []}


@respx.mock
@pytest.mark.parametrize(
    "patch",
    [
        {"include_details": "true"},
        {"include_details": 1},
        {"action": "start"},
        {"confirm": True},
        {"predictions": "private file"},
        {"project_id": "../other"},
    ],
)
async def test_no_implicit_detail_opt_in_or_remote_actions(patch):
    with pytest.raises(ToolError) as exc:
        await build(REQUIRED).call_tool(NAME, {**PROJECT, **patch})
    assert "private" not in str(exc.value)
    assert not respx.calls


@respx.mock
@pytest.mark.parametrize(
    "payload",
    [
        {"runs": [RUN, RUN]},
        {"runs": [RUN], "extra": "private data"},
        {"runs": [{**RUN, "status": "private"}]},
        {"runs": [{**RUN, "id": "private/path"}]},
        {"runs": [{**RUN, "revision": True}]},
        {"runs": [{**RUN, "created_at": "private"}]},
        {"runs": [{**RUN, "updated_at": "private"}]},
        {"runs": [{**RUN, "details": "private"}]},
        {"runs": [{**RUN, "title": "private data"}]},
    ],
)
async def test_unexpected_or_ambiguous_receipts_do_not_leak_backend_details(payload):
    respx.get(URL).respond(json=payload)
    with pytest.raises(ToolError) as exc:
        await build(REQUIRED).call_tool(NAME, PROJECT)
    assert "private" not in str(exc.value)


@respx.mock
async def test_access_denial_does_not_leak_the_other_account():
    respx.get(URL).respond(status_code=404, json={"detail": "private goal"})
    with pytest.raises(ToolError) as exc:
        await build(REQUIRED).call_tool(NAME, {**PROJECT, "include_details": True})
    assert "private" not in str(exc.value)
