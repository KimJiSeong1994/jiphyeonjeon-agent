"""Synthetic provider and model responses for the disposable graph runtime only."""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace


def install(folder: Path) -> None:
    import networkx as nx
    import routers.search as router
    from app.SearchAgent import graph_research
    from src.collector.paper import kci_citation_graph, kci_searcher

    if folder != Path.cwd() / "data" or (folder / "kci.db").exists():
        raise RuntimeError("Refusing to populate an existing index")
    index = folder / "kci.db"
    os.environ["KCI_DB_PATH"] = str(index)
    with closing(sqlite3.connect(index)) as db, db:
        db.executescript(kci_searcher._SCHEMA)
        db.executemany(
            "INSERT INTO kci(rowid,title,year,abstract) VALUES (?,?,?,?)",
            [
                (1, "시작", 2020, "시작 논문"),
                (2, "후속", 2021, "첫 연구"),
                (3, "추가", 2022, "모형 재평가"),
            ],
        )
    with closing(sqlite3.connect(kci_citation_graph.graph_path(index))) as db, db:
        db.executescript(kci_citation_graph._SCHEMA)
        db.executemany("INSERT INTO kci_cites VALUES(?,?,'doi')", [(2, 1), (3, 2)])

    graph = nx.MultiDiGraph()
    for i in (1, 2):
        graph.add_node(
            f"doi:10.1000/{i}",
            title=f"Study {i}",
            abstract=f"Observed retrieval result {i}.",
            doi=f"10.1000/{i}",
            url=f"https://doi.org/10.1000/{i}",
            source="openalex",
            search_query="private-marker",
        )
    graph.add_edge("doi:10.1000/2", "doi:10.1000/1", edge_type="CITES")

    def provider(*args, **kwargs):
        if '"Bench"' in args[0]:
            text = "📄 Background and methods. " * 40
            return [
                {
                    **graph.nodes["doi:10.1000/1"],
                    "abstract": text + "Bench did not improve recall in the replication.",
                }
            ]
        return [dict(graph.nodes["doi:10.1000/1"])]

    def model(client, **kwargs):
        request = json.loads(kwargs["messages"][1]["content"])
        if "abstracts" in request:
            result = {"selections": [{"index": 1, "quote": "Observed retrieval result 2."}]}
        elif '"Bench"' in request["question"]:
            result = {"action": "stop"}
        elif len(request["observations"]) == 1:
            result = {"action": "citing", "index": 0}
        else:
            result = {"action": "stop"}
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(result)))]
        )

    for name in ("arxiv_searcher", "openalex_searcher", "dblp_searcher"):
        setattr(router.search_agent, name, SimpleNamespace(search=provider))
    router.get_openai_client = lambda: SimpleNamespace(with_options=lambda **kw: object())
    router._hybrid_ranker = None
    router._load_graph_cached = lambda: graph
    graph_research.create_chat_completion = model
