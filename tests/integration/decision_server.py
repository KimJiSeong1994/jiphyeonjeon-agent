"""Local-only fixture. Seed two disposable accounts, generate a PDF and serve the real API."""

import json
import os
import socket
import sys
from pathlib import Path


def serve() -> None:
    import api_server
    import fitz
    import uvicorn
    from app.assistant.tools import pdf_bytes_to_text
    from app.DeepAgent.review_orchestrator import verify_report_claims
    from app.DeepAgent.workspace_manager import WorkspaceManager
    from routers.auth import _hash_password
    from routers.deps.storage import _get_user_db, persist_review_session

    password = sys.stdin.readline().strip()
    if not password or Path(os.environ["DATA_DIR"]).resolve() != Path.cwd() / "data":
        raise RuntimeError("Use the isolated integration test runner.")
    users = _get_user_db()
    for name in ("author", "reader"):
        if users.get(name):
            raise RuntimeError("Fixture needs empty account storage.")
        users.create_account(
            name,
            {
                "password_hash": _hash_password(password),
                "role": "user",
                "created_at": "2026-01-01T00:00:00",
            },
        )
    with fitz.open() as doc:
        doc.new_page().insert_text((40, 40), "A synthetic report on model quality.")
        page = doc.new_page(width=900, height=300)
        for y in (50, 80, 110, 140):
            page.draw_line((50, y), (850, y))
        for x in range(50, 851, 100):
            page.draw_line((x, 50), (x, 140))
        for i, row in enumerate(
            [
                (
                    "Method",
                    "Recall",
                    "Precision",
                    "Dataset",
                    "Split",
                    "Model",
                    "Budget",
                    "Protocol",
                ),
                ("Baseline", "72.50%", "67.00%", "local", "test", "8B", "8k", "Recall @ 10"),
                ("Candidate", "74.25%", "70.50%", "local", "test", "8B", "8k", "Recall @ 10"),
            ]
        ):
            for j, value in enumerate(row):
                page.insert_text((55 + j * 100, 70 + i * 30), value)
        full_text = pdf_bytes_to_text(doc.tobytes(), include_tables=True)
    paper = {"doc_id": "local-paper", "title": "A synthetic report"}
    report = (
        "### Paper 1: A synthetic report\n\nBaseline Recall is 72.50%.\n"
        "Candidate Recall is 74.25%.\nCandidate Recall is 70.50%."
    )
    workspace = WorkspaceManager()
    verified = verify_report_claims(report, [{**paper, "full_text": full_text}], [], workspace)
    (workspace.session_path / "reports" / "test.md").write_text(report)
    saved = persist_review_session(
        workspace.session_id,
        {
            "username": "author",
            "account_incarnation": users.get("author")["account_incarnation"],
            "workspace_path": str(workspace.session_path),
            "mode": "full",
            "status": "completed",
            "report_available": True,
            "num_papers": 1,
            "papers_data": [paper],
            "verification_stats": verified["statistics"],
        },
    )
    if not saved:
        raise RuntimeError("Fixture persistence failed")
    # Do not start optional model downloads or scheduled crawlers in this isolated test.
    api_server._initialize_account_authority()
    if os.getenv("JH_GRAPH_AGENTIC_RAG") == "1":
        from graph_fixture import install

        install(Path.cwd() / "data")
    if os.getenv("JH_TEST_BROWSER") == "1":
        from fastapi.responses import FileResponse
        from fastapi.staticfiles import StaticFiles

        dist = Path(api_server.__file__).parent / "web-ui" / "dist"
        api_server.app.mount("/assets", StaticFiles(directory=dist / "assets"))

        @api_server.app.get("/mypage")
        def serve_web_app():
            return FileResponse(dist / "index.html")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(
            api_server.app, lifespan="off", log_level="warning", access_log=False
        )
        Path("ready.tmp").write_text(json.dumps({"port": port, "session": workspace.session_id}))
        Path("ready.tmp").rename("ready.json")
        uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    serve()
