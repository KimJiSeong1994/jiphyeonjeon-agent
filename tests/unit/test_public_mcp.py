"""An explicit public registration must not inherit account access from a project."""

import json
import sys

import httpx
import pytest
import respx
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.capability import discover_capabilities
from jiphyeonjeon_mcp.config import load_settings
from jiphyeonjeon_mcp.server import _build_offline_server, _build_server, main

HOST = "http://public.test"


@respx.mock
async def test_public_server_is_read_only_even_with_an_inherited_token(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JIPHYEONJEON_TOKEN", "from-parent")
    (tmp_path / ".env").write_text("JIPHYEONJEON_TOKEN=from-project\nJIPHYEONJEON_VERIFY_SSL=0")
    mcp = _build_offline_server()
    tools = await mcp.list_tools()
    assert {t.name for t in tools} == {"search_review_knowledge", "compare_papers"}
    assert all(t.inputSchema["additionalProperties"] is False for t in tools)
    result = (await mcp.call_tool("search_review_knowledge", {"query": "gfm-rag"}))[1]
    assert result["results"][0]["slug"] == "gfm-rag"
    with pytest.raises(ToolError, match="로그인"):
        await mcp.call_tool(
            "compare_papers",
            {
                "observations": [
                    {"session_id": "private", "claim_id": "a"},
                    {"session_id": "private", "claim_id": "b"},
                ]
            },
        )
    assert not respx.calls


@respx.mock
async def test_profile_keeps_account_bound_to_its_backend(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JIPHYEONJEON_TOKEN", "unrelated")
    (tmp_path / ".env").write_text(
        "JIPHYEONJEON_BASE_URL=http://wrong.test\nJIPHYEONJEON_VERIFY_SSL=0"
    )
    path = tmp_path / "account.json"
    path.write_text(json.dumps({"token": "profile-secret", "base_url": HOST, "timeout": 90}))
    path.chmod(0o600)
    settings = load_settings(path)
    assert settings.normalized_base_url == HOST and settings.verify_ssl
    probe = respx.get(HOST + "/api/version").mock(
        return_value=httpx.Response(200, json={"version": "1", "capabilities": ["deep_review"]})
    )
    _, names = _build_server(settings, await discover_capabilities(settings))
    assert "start_review" in names
    assert probe.calls.last.request.headers["authorization"] == "Bearer profile-secret"
    path.chmod(0o644)
    with pytest.raises(SystemExit):
        load_settings(path)
    path.chmod(0o600)
    path.write_text('{"token":"profile-secret"}')
    with pytest.raises(SystemExit):
        load_settings(path)
    assert "profile-secret" not in capsys.readouterr().err


def test_unauthenticated_mode_requires_explicit_opt_in(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("JIPHYEONJEON_TOKEN", raising=False)
    with pytest.raises(SystemExit):
        load_settings()
    with pytest.raises(SystemExit):
        monkeypatch.setattr(sys, "argv", ["mcp", "--profile", "missing", "--offline"])
        main()
