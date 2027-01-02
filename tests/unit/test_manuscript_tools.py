"""Exercise the manuscript tools through real FastMCP validation without a live account."""

import copy
import json

import httpx
import pytest
import respx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from jiphyeonjeon_mcp.capability import ServerCapabilities
from jiphyeonjeon_mcp.client import JiphyeonjeonClient
from jiphyeonjeon_mcp.tools import register_all
from jiphyeonjeon_mcp.tools.manuscript import _split
from tests.unit.test_tools import _settings

HOST = "http://backend.test"
BASE = HOST + "/api/me/research-projects/project1/manuscript"
READ = "get_project_manuscript"
PAGES = "read_manuscript_pages"
RUBRIC = "get_review_rubric"
SAVE = "save_project_manuscript"
REVIEW = "save_manuscript_review"
TOOLS = {READ, PAGES, RUBRIC, SAVE, REVIEW}
CAPS = {"research_projects", "research_manuscript"}
PROJECT = {"project_id": "project1"}
WRITE = {**PROJECT, "revision": 3, "confirm": True}
QUOTE = "Accuracy rose on the 24 held-out questions."
FINDING = {
    "role": "method",
    "check": "M10",
    "severity": "major",
    "quote": QUOTE,
    "comment": "No interval is reported.",
    "suggestion": "",
    "basis": "verified",
}
SAVED_FINDING = {
    **FINDING,
    "id": "round101",
    "page": 2,
    "present": True,
    "response": {"status": "open", "note": ""},
}
ROUND = {
    "id": "round1",
    "team": "advisor",
    "label": "",
    "summary": "",
    "created_at": "2027-01-01T00:00:00Z",
    "current": True,
    "findings": [SAVED_FINDING],
}
CLAIM = {"id": "c1", "text": "Routing helps.", "evidence": ["a" * 64], "quote": QUOTE}
STATE = {
    "revision": 3,
    "profile": "general",
    "message": "Route by type.",
    "profiles": [{"id": "general"}],
    "roles": {"advisor": [{"id": "method", "label": "방법"}], "peer": []},
    "document": {
        "id": "doc1",
        "title": "Draft",
        "available": True,
        "page_count": 4,
        "char_count": 900,
    },
    "claims": [{**CLAIM, "page": 2}],
    "lint": [{"check": "placeholder", "page": 1}],
    "rounds": [ROUND],
    "checklist": [
        {"id": "a1", "text": "A?", "answer": "yes", "note": "done"},
        {"id": "a2", "text": "B?", "answer": "", "note": ""},
    ],
}


def build(caps=CAPS):
    mcp = FastMCP(name="manuscript")

    async def factory():
        return JiphyeonjeonClient(_settings())

    register_all(mcp, factory, ServerCapabilities(version="1.1", capabilities=frozenset(caps)))
    return mcp


async def call(name, **args):
    return (await build().call_tool(name, args))[1]


def sent(route):
    return json.loads(route.calls.last.request.content)


async def test_registration_requires_both_capabilities():
    for caps in ({"research_projects"}, {"research_manuscript"}):
        assert {t.name for t in await build(caps).list_tools()}.isdisjoint(TOOLS)
    tools = {t.name: t for t in await build().list_tools()}
    assert set(tools) >= TOOLS
    for name in TOOLS:
        assert tools[name].inputSchema["additionalProperties"] is False
        assert tools[name].annotations.readOnlyHint is (name not in {SAVE, REVIEW})


@respx.mock
async def test_read_returns_the_server_view_or_reports_an_incomplete_one():
    route = respx.get(BASE).respond(json=STATE)
    assert await call(READ, **PROJECT) == STATE
    for change in ({"revision": True}, {"revision": -1}, {"lint": None}, {"rounds": "SECRET"}):
        route.respond(json={**STATE, **change})
        with pytest.raises(ToolError, match="불완전") as error:
            await call(READ, **PROJECT)
        assert "SECRET" not in str(error.value)


@respx.mock
async def test_pages_are_clamped_and_need_an_available_draft():
    manuscript = respx.get(BASE).respond(json=STATE)
    for number in (3, 4):
        respx.get(f"{HOST}/api/documents/doc1/pages/{number}").respond(
            json={"page": number, "text": f"text {number}", "page_count": 4}
        )
    result = await call(PAGES, **PROJECT, start_page=3, count=5)
    assert result == {
        "document_id": "doc1",
        "title": "Draft",
        "page_count": 4,
        "pages": [{"page": 3, "text": "text 3"}, {"page": 4, "text": "text 4"}],
    }
    before = len(respx.calls)
    with pytest.raises(ToolError, match="4쪽"):
        await call(PAGES, **PROJECT, start_page=5)
    for document in (None, {**STATE["document"], "available": False}):
        manuscript.respond(json={**STATE, "document": document})
        with pytest.raises(ToolError, match="본문이 없거나"):
            await call(PAGES, **PROJECT)
    assert len(respx.calls) == before + 3  # only the manuscript record was read


@respx.mock
async def test_rubric_for_one_team_keeps_only_cited_sources():
    advisor = [{"id": "method", "checks": [{"id": "M1", "sources": ["s1"]}]}]
    peer = [{"id": "novelty", "checks": [{"id": "N1", "sources": ["s2"]}]}]
    rubric = {
        "profiles": [{"id": "general"}],
        "teams": {"advisor": advisor, "peer": peer},
        "guards": [{"claim": "Not novel.", "admissible": "A named earlier paper."}],
        "sources": {"s1": {"title": "one"}, "s2": {"title": "two"}},
    }
    route = respx.get(BASE + "/rubric").respond(json=rubric)
    assert await call(RUBRIC, **PROJECT) == rubric
    assert await call(RUBRIC, **PROJECT, team="peer") == {
        "profiles": rubric["profiles"],
        "teams": {"peer": peer},
        "guards": rubric["guards"],
        "sources": {"s2": {"title": "two"}},
    }
    for change in ({"teams": {"advisor": advisor}}, {"guards": ["text"]}, {"guards": None}):
        route.respond(json={**rubric, **change})
        with pytest.raises(ToolError, match="불완전"):
            await call(RUBRIC, **PROJECT, team="peer")


def test_pages_split_at_lines_and_cut_long_lines_between_words():
    text = "짧은 줄\n" * 900 + "word " * 2000 + "\n" + "가" * 9000
    pages = _split(text)
    assert "".join(pages) == text and max(map(len, pages)) <= 4000
    assert pages[0].endswith("\n")
    assert all(p.endswith(" ") for p in pages if p.startswith("word") and "\n" not in p)


@respx.mock
async def test_draft_upload_links_the_new_document(tmp_path):
    draft = tmp_path / "논문.MD"
    draft.write_text("A sentence of the draft.\n" * 400, encoding="utf-8")
    respx.get(BASE).respond(json=STATE)
    upload = respx.post(HOST + "/api/documents").respond(status_code=201, json={"id": "doc2"})
    document = {**STATE["document"], "id": "doc2"}
    put = respx.put(BASE + "?revision=3").respond(
        json={**STATE, "revision": 4, "document": document, "blind_review": True}
    )
    result = await call(SAVE, **WRITE, path=str(draft), title="다른 제목")
    assert result == {
        **PROJECT,
        "revision": 4,
        "document": document,
        "claim_count": 1,
        # The settings that decide which checks ran are reported with every save.
        "profile": "general",
        "blind_review": True,
        "lint": STATE["lint"],
        # The real name and size are reported whatever title was given.
        "uploaded": {"file": "논문.MD", "char_count": 10_000, "page_count": 3},
    }
    body = sent(upload)
    assert body["title"] == "다른 제목" and body["page_count"] == len(body["pages"]) == 3
    assert all(len(page) <= 4000 for page in body["pages"])
    assert "".join(body["pages"]) == draft.read_text(encoding="utf-8")
    assert sent(put) == {"document_id": "doc2"}
    assert [c.request.method for c in respx.calls] == ["GET", "POST", "PUT"]
    put.respond(json={**STATE, "revision": 4})  # still the old draft
    with pytest.raises(ToolError, match="확인할 수 없습니다"):
        await call(SAVE, **WRITE, path=str(draft))
    assert sent(upload)["title"] == "논문.MD"


@respx.mock
async def test_a_refused_upload_is_deleted_but_an_unconfirmed_one_is_kept(tmp_path):
    draft = tmp_path / "draft.md"
    draft.write_text("A sentence of the draft.\n" * 20, encoding="utf-8")
    respx.get(BASE).respond(json=STATE)
    respx.post(HOST + "/api/documents").respond(status_code=201, json={"id": "doc2"})
    put = respx.put(BASE + "?revision=3")
    delete = respx.delete(HOST + "/api/documents/doc2").respond(status_code=500)
    for failure in ({"status_code": 503}, {"status_code": 408}):
        put.respond(**failure)
        with pytest.raises(ToolError):
            await call(SAVE, **WRITE, path=str(draft))
    put.mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(ToolError, match="타임아웃"):
        await call(SAVE, **WRITE, path=str(draft))
    assert not delete.called
    put.mock(side_effect=None)
    for count, status in enumerate((409, 422), 1):
        put.respond(status_code=status, json={"detail": "linking refused"})
        # A failed cleanup must not hide why the save was refused.
        with pytest.raises(ToolError, match="linking refused"):
            await call(SAVE, **WRITE, path=str(draft))
        assert delete.call_count == count
    # Without an upload there is nothing of ours to delete.
    with pytest.raises(ToolError, match="linking refused"):
        await call(SAVE, **WRITE, message="x")
    assert delete.call_count == 2


@respx.mock
async def test_unsuitable_files_are_refused_before_any_request(tmp_path):
    good = "SECRET sentence. " * 30
    files = {
        "paper.pdf": good.encode(),
        "noextension": good.encode(),
        "huge.md": b"a" * (2**20 + 1),
        "long.md": b"a" * 200_001,
        "short.txt": b"SECRET" + b" " * 500,
        "latin.tex": good.encode() + b"\xff",
    }
    for name, data in files.items():
        (tmp_path / name).write_bytes(data)
    (tmp_path / "folder.md").mkdir()
    (tmp_path / "link.md").symlink_to(tmp_path / "noextension")
    paths = [str(tmp_path / n) for n in (*files, "folder.md", "missing.md")]
    for path in (*paths, "README.md", "bad\0.md"):
        with pytest.raises(ToolError) as error:
            await call(SAVE, **WRITE, path=path)
        assert "SECRET" not in str(error.value) and str(tmp_path) not in str(error.value)
        if "\0" in path:
            assert "절대 경로로 지정한 일반 파일" in str(error.value)
    assert not respx.calls


@respx.mock
async def test_hidden_and_linked_files_are_refused_before_any_request(tmp_path):
    hidden = tmp_path / ".private"
    hidden.mkdir()
    for file in (hidden / "draft.md", tmp_path / ".draft.md", tmp_path / "real.md"):
        file.write_text("SECRET sentence. " * 30, encoding="utf-8")
    (tmp_path / "link.md").symlink_to(tmp_path / "real.md")
    (tmp_path / "folder").symlink_to(hidden)
    for name, message in {
        ".private/draft.md": "숨김 폴더",
        ".draft.md": "숨김 폴더",
        "folder/draft.md": "숨김 폴더",
        "link.md": "링크가 아닌",
    }.items():
        with pytest.raises(ToolError, match=message) as error:
            await call(SAVE, **WRITE, path=str(tmp_path / name))
        assert "SECRET" not in str(error.value) and str(tmp_path) not in str(error.value)
    assert not respx.calls


@respx.mock
async def test_support_and_blind_are_sent_and_an_unnamed_support_is_kept():
    claim = {**CLAIM, "support": "표 11; results.tsv"}
    state = {**STATE, "claims": [{**claim, "page": 2}], "blind": "", "blind_review": True}
    respx.get(BASE).respond(json=state)
    put = respx.put(BASE + "?revision=3").respond(json={**state, "revision": 4})
    assert await call(READ, **PROJECT) == state
    await call(SAVE, **WRITE, claims=[{**CLAIM, "text": "Edited."}], blind="no")
    assert sent(put) == {"claims": [{**claim, "text": "Edited."}], "blind": "no"}
    await call(SAVE, **WRITE, claims=[{**CLAIM, "support": ""}])
    assert sent(put) == {"claims": [{**CLAIM, "support": ""}]}
    for same in ({"claims": [CLAIM]}, {"blind": ""}):
        with pytest.raises(ToolError, match="변경사항이 없습니다"):
            await call(SAVE, **WRITE, **same)
    assert put.call_count == 2


@respx.mock
async def test_stale_revision_refuses_before_the_upload(tmp_path):
    draft = tmp_path / "draft.tex"
    draft.write_text("A sentence of the draft.\n" * 20, encoding="utf-8")
    respx.get(BASE).respond(json={**STATE, "revision": 4})
    with pytest.raises(ToolError, match="변경되었습니다"):
        await call(SAVE, **WRITE, path=str(draft))
    assert [c.request.method for c in respx.calls] == ["GET"]


@respx.mock
async def test_only_named_fields_are_sent():
    respx.get(BASE).respond(json=STATE)
    put = respx.put(BASE + "?revision=3").respond(json={**STATE, "revision": 4})
    reply = {"round101": {"status": "fixed", "note": "N" * 1500}}
    await call(
        SAVE, **WRITE, message="", checklist={"a2": {"answer": "no", "note": ""}}, responses=reply
    )
    assert sent(put) == {
        "message": "",
        "checklist": {"a2": {"answer": "no", "note": ""}},
        "responses": reply,
    }
    for same in (
        {},
        {"profile": "general", "claims": [CLAIM]},
        {"checklist": {"a1": {"answer": "yes", "note": "done"}}},
        {"responses": {"round101": {"status": "open", "note": ""}}},
    ):
        with pytest.raises(ToolError, match="변경사항이 없습니다"):
            await call(SAVE, **WRITE, **same)
    assert put.call_count == 1


@respx.mock
@pytest.mark.parametrize(
    "name, args",
    [
        (SAVE, {"confirm": False, "message": "x"}),
        (SAVE, {"confirm": 1, "message": "x"}),
        (SAVE, {"project_id": "../no", "message": "x"}),
        (SAVE, {"title": "title without a draft"}),
        (SAVE, {"claims": [CLAIM, CLAIM]}),
        (SAVE, {"claims": [{**CLAIM, "page": 2}]}),
        (SAVE, {"claims": [{**CLAIM, "evidence": ["fake"]}]}),
        (SAVE, {"claims": [{**CLAIM, "support": "x" * 301}]}),
        (SAVE, {"blind": "SECRET"}),
        (SAVE, {"responses": {"round101": {"status": "fixed", "note": "x" * 1501}}}),
        (SAVE, {"checklist": {"a1": {"answer": "maybe"}}}),
        (REVIEW, {"confirm": False, "team": "advisor", "findings": [FINDING]}),
        (REVIEW, {"team": "chair", "findings": [FINDING]}),
        (REVIEW, {"team": "peer", "findings": []}),
        (REVIEW, {"team": "peer", "findings": [FINDING] * 41}),
        (REVIEW, {"team": "peer", "findings": [{**FINDING, "quote": "SECRET"}]}),
        (REVIEW, {"team": "peer", "findings": [{**FINDING, "basis": "SECRET"}]}),
    ],
)
async def test_rejected_before_network(name, args):
    with pytest.raises(ToolError) as error:
        await call(name, **{**WRITE, **args})
    assert "SECRET" not in str(error.value)
    assert not respx.calls


@respx.mock
async def test_review_round_is_posted_once_and_confirmed():
    missing = {**FINDING, "quote": "", "comment": "No baseline is named."}
    stored = copy.deepcopy(STATE)
    stored["revision"] = 4
    stored["rounds"].append(
        {
            **ROUND,
            "id": "round2",
            "findings": [
                {**SAVED_FINDING, "id": "round200"},
                {**SAVED_FINDING, **missing, "id": "round201"},
            ],
        }
    )
    route = respx.post(BASE + "/rounds").respond(json=stored)
    args = {**WRITE, "team": "advisor", "findings": [FINDING, missing], "label": "1차"}
    assert await call(REVIEW, **args) == {
        **PROJECT,
        "revision": 4,
        "round_id": "round2",
        "finding_count": 2,
        # The ids let the agent record replies without reading the record again.
        "finding_ids": ["round200", "round201"],
        "unquoted_count": 1,
    }
    assert sent(route) == {
        "revision": 3,
        "confirm": True,
        "team": "advisor",
        "label": "1차",
        "summary": "",
        "findings": [FINDING, missing],
    }
    route.respond(json={**STATE, "revision": 4})  # the round is not there
    with pytest.raises(ToolError, match="확인할 수 없습니다"):
        await call(REVIEW, **args)
    detail = "2번 지적의 인용문을 현재 원고에서 찾지 못했습니다."
    route.respond(status_code=422, json={"detail": detail})
    invented = {**FINDING, "quote": "SECRET accuracy rose everywhere."}
    with pytest.raises(ToolError, match="2번 지적") as error:
        await call(REVIEW, **{**args, "findings": [FINDING, invented]})
    assert "SECRET" not in str(error.value)
    assert route.call_count == 3
