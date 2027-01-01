"""Run the packaged MCP transport against an isolated authenticated backend."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from tests.integration.test_decision_runtime import (  # noqa: F401
    BACKEND,
    _call,
    _stdio,
    local_backend,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not BACKEND or not (Path(BACKEND) / "app/SearchAgent/graph_research.py").exists(),
        reason="Set JH_TEST_BACKEND to a checkout with graph search",
    ),
]


@pytest.mark.parametrize("local_backend", ["graph"], indirect=True)
async def test_graph_runtime(tmp_path, local_backend):  # noqa: F811
    proc, password, _ = local_backend
    ready = tmp_path / "ready.json"
    async with asyncio.timeout(70):
        while not ready.exists():
            if proc.poll() is not None:
                pytest.fail((tmp_path / "server.log").read_text()[-2000:])
            await asyncio.sleep(0.1)
        url = f"http://127.0.0.1:{json.loads(ready.read_text())['port']}"
        async with httpx.AsyncClient(
            base_url=url, trust_env=False, transport=httpx.AsyncHTTPTransport(retries=3)
        ) as api:
            login = await api.post(
                "/api/auth/login", json={"username": "author", "password": password}
            )
            login.raise_for_status()
            async with _stdio(tmp_path, url, login.json()["access_token"]) as session:
                names = {t.name for t in (await session.list_tools()).tools}
                assert {"trace_kci_citations", "search_graph_papers"} <= names
                result = await _call(session, "search_graph_papers", query="retrieval")
                assert result["answer"] == [
                    {"paper_key": "doi:10.1000/2", "quote": "Observed retrieval result 2."}
                ]
                assert result["metadata"]["trace"][1]["action"] == "citing"
                assert result["metadata"]["evidence_version"] == 2
                assert "private-marker" not in str(result)
                held = await _call(session, "search_graph_papers", query='Study "Bench" recall')
                evidence = held["metadata"]["evidence"][0]
                assert held["metadata"]["answer_status"] == "review_required"
                assert held["metadata"]["answer_calls"] == 0 and held["answer"] == []
                assert evidence["signal"] == "negative" and evidence["start"] > 500
                actual = held["papers"][0]["abstract"][evidence["start"] : evidence["end"]]
                assert (
                    actual
                    == evidence["excerpt"]
                    == "Bench did not improve recall in the replication."
                )
                paths = await _call(
                    session, "trace_kci_citations", kci_id="ART000000001", query="재평가"
                )
                assert not paths["direct"]
                assert paths["indirect"][0]["kci_id"] == "ART000000003"
                assert len(paths["indirect"][0]["path"]) == 2
                reverse = await _call(
                    session,
                    "trace_kci_citations",
                    kci_id="ART000000003",
                    direction="references",
                    max_hops=1,
                )
                assert reverse["direct"][0]["kci_id"] == "ART000000002"
                assert not reverse["indirect"]
