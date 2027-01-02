"""Exercise the installed Codex CLI without a model turn or the user's config."""

import asyncio
import json
import os
import sys
from pathlib import Path

SETUP = Path(__file__).resolve().parents[2] / "scripts" / "setup_client.py"


async def exercise_codex(
    tmp_path,
    base_url,
    token,
    session_id,
    has_workspace=False,
    has_agent=False,
    has_runs=False,
    has_benchmarks=False,
    has_logic=False,
    has_workflow=False,
    has_graph=False,
    has_manuscript=False,
):
    home = tmp_path / "codex user"
    codex_home = home / ".codex"
    await asyncio.to_thread(codex_home.mkdir, parents=True)
    env = {"HOME": str(home), "CODEX_HOME": str(codex_home), "PATH": os.environ["PATH"]}
    for offline in (True, False):
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            str(SETUP),
            "--client",
            "codex",
            *(["--offline"] if offline else []),
            cwd=home,
            env={**env, "JIPHYEONJEON_TOKEN": token, "JIPHYEONJEON_BASE_URL": base_url},
        )
        assert await proc.wait() == 0
        config = await asyncio.to_thread((codex_home / "config.toml").read_text)
        assert token not in config
        server = await asyncio.create_subprocess_exec(
            "codex",
            "app-server",
            cwd=home,
            env=env,
            limit=4 * 1024 * 1024,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            await _exercise_server(
                server,
                home,
                offline,
                session_id,
                has_workspace,
                has_agent,
                has_runs,
                has_benchmarks,
                has_logic,
                has_workflow,
                has_graph,
                has_manuscript,
            )
        finally:
            server.stdin.close()
            try:
                await asyncio.wait_for(server.wait(), 3)
            except TimeoutError:
                server.terminate()
                await server.wait()


async def _exercise_server(
    proc,
    home,
    offline,
    session_id,
    has_workspace,
    has_agent,
    has_runs,
    has_benchmarks,
    has_logic,
    has_workflow,
    has_graph,
    has_manuscript,
):
    seq = 0

    def send(message):
        proc.stdin.write((json.dumps(message) + "\n").encode())

    async def request(method, params):
        nonlocal seq
        seq += 1
        send({"id": seq, "method": method, "params": params})
        await proc.stdin.drain()
        async with asyncio.timeout(20):
            while raw := await proc.stdout.readline():
                message = json.loads(raw)
                if "method" in message:
                    assert "id" not in message, message["method"]
                    continue
                if message.get("id") == seq:
                    assert "error" not in message, message.get("error")
                    return message["result"]
        raise AssertionError(f"Codex stopped while handling {method}")

    await request(
        "initialize",
        {
            "clientInfo": {"name": "jh_integration", "version": "1.0.0"},
            "capabilities": {"experimentalApi": True},
        },
    )
    send({"method": "initialized", "params": {}})
    skills = await request("skills/list", {"cwds": [str(home)], "forceReload": True})
    found = {s["name"] for entry in skills["data"] for s in entry["skills"]}
    assert {"jh-research-decision", "jh-setup", "jh-update"} <= found
    thread = await request(
        "thread/start",
        {
            "cwd": str(home),
            "ephemeral": True,
            "approvalPolicy": "never",
            "sandbox": "read-only",
        },
    )
    tid = thread["thread"]["id"]
    name = "jiphyeonjeon"
    inventory = await request("mcpServerStatus/list", {"threadId": tid, "serverName": name})
    tools = next(set(r["tools"]) for r in inventory["data"] if r["name"] == name)

    async def call(tool, **arguments):
        answer = await request(
            "mcpServer/tool/call",
            {
                "threadId": tid,
                "server": name,
                "tool": tool,
                "arguments": arguments,
            },
        )
        assert not answer.get("isError"), answer["content"]
        return answer.get("structuredContent") or json.loads(answer["content"][0]["text"])

    if offline:
        assert tools == {"search_review_knowledge", "compare_papers"}
        result = await call("search_review_knowledge", query="gfm-rag")
        assert result["results"][0]["slug"] == "gfm-rag"
        comparison = await call(
            "compare_papers",
            observations=[
                dict(review_slug="gfm-rag", line=58, row=r, column="HotpotQA", component="R@2")
                for r in ("ColBERTv2", "GFM-RAG (한 번 검색)")
            ],
        )
        assert comparison["comparisons"][0]["difference"] == 13.6
        print("PASS: Codex offline discovery and metric comparison")
    else:
        assert (
            len(tools)
            == 19
            + 3 * has_workspace
            + 2 * has_agent
            + has_runs
            + has_benchmarks
            + has_logic
            + has_workflow
            + 2 * has_graph
            + 5 * has_manuscript
            and "search_papers" in tools
        )
        assert ("get_project_experiments" in tools) == has_runs
        assert ("get_project_benchmarks" in tools) == has_benchmarks
        assert ("check_project_argument" in tools) == has_logic
        assert ("plan_project_research" in tools) == has_workflow
        assert ("save_manuscript_review" in tools) == has_manuscript
        if has_agent:
            assert {"get_project_proposals", "propose_project_experiment"} <= tools
        if has_workspace:
            assert {
                "get_project_workspace",
                "query_project_evidence",
                "save_project_evidence",
            } <= tools
        result = await call("get_review_evidence", session_id=session_id, limit=1)
        assert result["total"] == 3 and result["claims"][0]["evidence_source"]["page"] == 2
        print(f"PASS: Codex authenticated discovery of {len(tools)} tools and account evidence")
