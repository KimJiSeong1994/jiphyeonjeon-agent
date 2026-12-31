<div align="center">
  <h1>jiphyeonjeon-agent</h1>

  <p><strong>Bring 집현전 to Claude — 논문 검색 · 딥리뷰 · 북마크 · 커리큘럼까지 Claude 대화창에서</strong></p>

  [![CI](https://img.shields.io/github/actions/workflow/status/KimJiSeong1994/jiphyeonjeon-agent/ci.yml?branch=main&style=for-the-badge&label=CI)](https://github.com/KimJiSeong1994/jiphyeonjeon-agent/actions/workflows/ci.yml)
  [![License](https://img.shields.io/badge/License-Apache_2.0-green?style=for-the-badge)](./LICENSE)
  [![Python](https://img.shields.io/badge/Python-3.12-3776ab?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
  [![Claude Code Compatible](https://img.shields.io/badge/Claude_Code-Compatible-blue?style=for-the-badge)](https://claude.ai)
  [![Release](https://img.shields.io/github/v/release/KimJiSeong1994/jiphyeonjeon-agent?include_prereleases&style=for-the-badge)](https://github.com/KimJiSeong1994/jiphyeonjeon-agent/releases)
</div>

<!-- mcp-name: io.github.KimJiSeong1994/jiphyeonjeon-agent -->

---

**Jiphyeonjeon (집현전) is an agent-native research workspace for academic papers.** It exposes 집현전 (PaperReviewAgent) as native MCP tools, so Claude — and any MCP client — can search papers across 6 sources, run **deep multi-agent paper reviews**, explore citation graphs, generate learning curricula, and draft figures, all from one conversation. Unlike search-only research MCP servers, it covers the full workflow: **discover → deeply review → learn → visualize → publish.**

한 번의 Claude 대화로 집현전의 모든 기능 접근. 자신의 계정 권한 그대로, 검색·리뷰·북마크·커리큘럼을 자동 실행합니다.

---

## Why jiphyeonjeon-agent?

- **Claude 대화 한 번으로 집현전 6개 소스 검색 (arXiv, Google Scholar, OpenAlex, DBLP, Connected Papers, OpenAlex Korean) 부터 딥리뷰·북마크·커리큘럼까지** — 자연어로 "GraphRAG 논문 5개 찾아서 리뷰해줘" 하면 자동 실행
- **내 집현전 계정 권한 그대로** — 북마크·리뷰 기록은 내 것만 보이고 수정됨
- **최대 19개 도구 + 9개 스킬** — Claude가 자연어 요청을 자동으로 매핑하는 에이전트 인터페이스
- **집현전 버전에 맞춰 노출 도구 집합 자동 조정** — capability negotiation으로 호환성 보장
- **로컬 머신 stdio — 외부 서버·OAuth 셋업 없이 즉시 동작**

> Named after the Jiphyeonjeon (집현전), the Hall of Worthies from the Joseon Dynasty — this bridge brings that collection of scholars into your Claude conversation.

---

## Quick Start

### Option 1: Claude 한 줄 설치 (추천)

Claude Code에서 다음 중 하나를 말하면 자동 설치됩니다:

```
"집현전 agent 설치해줘"
"jiphyeonjeon setup"
"집현전 연결해줘"
```

`/jh:setup` 스킬이 자동 트리거되어 설치 과정을 안내합니다.

**단계:**
1. Claude Code에 위 텍스트 입력
2. 집현전 username/password 물어봄 → 사용자가 터미널에서 `setup.sh` 실행
3. 설치 완료 — 이후 `/jh:*` 스킬 즉시 사용 가능

### Option 2: 터미널 원샷

```bash
# 1) clone — 경로는 자유 (아래는 예시)
git clone https://github.com/KimJiSeong1994/jiphyeonjeon-agent.git ~/jiphyeonjeon-agent
cd ~/jiphyeonjeon-agent

# 2) 한 번에 설치 (uv sync + JWT 발급 프롬프트 + claude mcp add + 스킬 복사)
bash scripts/setup.sh
```

집현전 username/password 프롬프트 → Claude MCP 등록 → 완료.

### Option 3: 수동 (고급)

JWT를 이미 가진 경우:

```bash
JIPHYEONJEON_TOKEN=<your-jwt> bash scripts/setup.sh
```

또는 `~/.claude/claude.json`에 수동 등록:

```json
{
  "mcpServers": {
    "jiphyeonjeon": {
      "command": "uv",
      "args": ["--directory", "path/to/jiphyeonjeon-agent", "run", "jiphyeonjeon-mcp"],
      "env": {
        "JIPHYEONJEON_TOKEN": "<your-jwt>",
        "JIPHYEONJEON_BASE_URL": "https://jiphyeonjeon.kr"
      }
    }
  }
}
```

**참고**: `.venv/bin/python -m jiphyeonjeon_mcp` 직접 호출도 가능하며, uv 오버헤드 없이 더 빠르게 기동됩니다.

---

## Features

### Tools (19)

| Tool | What it does | 집현전 엔드포인트 |
|------|------------|-------------------|
| `search_papers` | 키워드로 논문 검색 (6개 소스) | `POST /api/search` |
| `get_paper` | 단일 논문 메타데이터 조회 | `GET /api/papers/{id}` |
| `start_review` | 논문 딥리뷰 시작 (비동기 → session_id) | `POST /api/deep-review` |
| `get_review_status` | 리뷰 진행 상태 폴링 | `GET /api/deep-review/status/{id}` |
| `get_review_report` | 완료된 리뷰 보고서 조회 | `GET /api/deep-review/report/{id}` |
| `get_review_evidence` | 세션의 주장·반박·표 위치와 검증 방법을 페이지별로 조회 | `GET /api/deep-review/verification/{id}` |
| `search_review_knowledge` | 발행 리뷰와 연결된 자료·표 검색 | 패키지 내 공개 색인 |
| `compare_papers` | 출처에서 수치를 읽고 조건별 차이와 실험 기준 산출 | 공개 색인 또는 세션 근거 조회 |
| `get_research_project` | 내 프로젝트 목록 또는 지정 프로젝트 기록 | `GET /api/me/research-projects` |
| `record_research_decision` | 새 프로젝트 생성 또는 판단·실험 결과 추가 | `POST /api/me/research-projects`, `PUT /api/me/research-projects/{id}` |
| `list_bookmarks` | 내 북마크 목록 | `GET /api/bookmarks` |
| `add_bookmark` | 논문을 북마크 (metadata 직접 지정 가능) | `POST /api/bookmarks/from-paper` |
| `remove_bookmark` | 북마크 삭제 | `DELETE /api/bookmarks/{id}` |
| `create_curriculum` | 주제별 학습 커리큘럼 생성 | `POST /api/curricula/generate` |
| `explore_related` | 인용 그래프 탐색 (cite/cited-by) | `POST /api/bookmarks/{id}/citation-tree` |
| `generate_figure` | 방법론 텍스트 → SVG 다이어그램 | `POST /api/autofigure/method-to-svg` |
| `check_blog_draft` | 블로그 초안 사전 검증 (저장 없음) | 로컬 검증 |
| `create_blog_draft` | 블로그 초안 작성 (admin 권한) | `POST /api/blog/posts` |
| `update_blog_draft` | 기존 블로그 초안 부분 수정 (항상 비공개 유지) | `PUT /api/blog/posts/{id}` |

### Skills (9)

스킬은 여러 도구를 조합해 복잡한 워크플로우를 자동 실행합니다. `make install-skills`로 설치하면 트리거 키워드가 자동 인식됩니다.

| 스킬 | 트리거 | 흐름 |
|------|-------|------|
| `/jh:setup` | "집현전 agent 설치", "jiphyeonjeon setup" | 집현전 로그인 → JWT 발급 → Claude MCP 등록 → 스킬 복사 |
| `/jh:review-paper` | "딥리뷰", "deep review", "review this paper" | search → start_review → 폴링 → 리뷰 표시 |
| `/jh:research-decision` | "적용할 방법을 비교하고 실험을 설계해줘" | 근거 조회 → 비교 조건 확인 → 실험 설계 → 요청 시 기록 |
| `/jh:find-papers` | "논문 찾아줘", "find papers", "이런 조건의 논문" | 조건 정리 → 검색 → 조건별 확인 → 부족하면 재검색(최대 3회) |
| `/jh:build-curriculum` | "커리큘럼", "study plan", "학습 경로" | 주제·난이도 입력 → 커리큘럼 생성 |
| `/jh:daily-digest` | "오늘 논문", "digest", "브리핑", "daily update" | 북마크 기반 일일 브리핑 생성 |
| `/jh:explore` | "관련 논문", "citation tree", "more like this" | 특정 논문 주변 인용 그래프 탐색 |
| `/jh:draft-blog` | "블로그 초안", "blog draft", "post draft" | 여러 논문 기반 블로그 포스트 작성 |
| `/jh:update` | "집현전 업데이트", "jiphyeonjeon update" | 안전한 in-place 업데이트 + 스킬 재설치 |

스킬 설치:

```bash
make install-skills   # ~/.claude/skills/ 로 복사
```

### 연구 판단 예시

> GraphRAG와 토큰량을 맞춘 RAG를 8B 모델에서 비교해 줘. 전체 정확도와 시간 관계 질문을 나눠 보고, 우리 프로젝트에서 재검증할 항목을 알려 줘.

`/jh:research-decision`으로 [비교 예시와 검증 범위](./docs/research-decisions.md)를 따라갈 수 있습니다. 정밀 리뷰 도구는 `deep_review`, 프로젝트 읽기·기록은 `research_projects`를 알린 서버에서만 등록합니다. 공개 색인에는 리뷰 261편이 들어 있습니다. [원문과 대조한 범위와 예시](./docs/review-evidence-coverage.md)에서 기본 비교를 지원하는 표와 조건을 확인할 수 있습니다.

### 검색·리뷰 답변 예시

논문을 비교할 때는 **판단에 필요한 결론을 먼저** 제시하고, 같은 근거에서 뽑은 수치와 비교 기준을 이어서 보여 줍니다. 아래 수치는 답변 형식을 설명하기 위한 가상 예시입니다.

> **검색**에서 중복을 제외한 5편(2023~2025년) 중 4편의 인용 수를 확인했습니다. 논문 A는 20회 인용됐습니다. 이번 검색에서 OpenAlex의 2024년 논문 3편 중 중앙값은 8회로, A가 12회 더 많습니다.
>
> **딥리뷰**에서 A는 같은 평가셋에서 기준 모델보다 정확도가 3.0%p 높았지만, 요청당 처리 시간은 5ms 늘었습니다.
>
> | 평가 조건 | 지표 | 기준 모델 | 논문 A | 차이 | 근거 |
> |---|---|---:|---:|---:|---|
> | 테스트 1,000건 | 정확도 ↑ | 81.0% | 84.0% | +3.0%p | A 표 1 |
> | 동일 장비·배치 1 | 처리 시간 ↓ | 20ms | 25ms | +5ms | A 표 2 |
>
> 논문 B는 다른 평가셋을 사용해 A와 정확도를 직접 비교하기 어렵습니다.

기존 MCP 도구가 원본과 함께 `answer_brief`를 반환합니다. 답변의 문장과 표는 이 데이터를 읽는 클라이언트가 작성합니다. 별도의 화면이나 추가 설정은 필요하지 않습니다.

### Safety & Protocol

- **Capability Negotiation** — `GET /api/version`의 성공 응답을 그대로 따르고 최소 MCP 버전을 검증. 프로브 실패·구형 서버는 공개 읽기 도구 2개(`search_papers`, `get_paper`)만 보수적으로 등록.
- **Path Traversal Defense** — 모든 URL 내 id는 정규식 검증 (`[a-zA-Z0-9\-_.:]` 범위, 최대 200자).
- **Prompt-Injection Framing** — 백엔드 에러 메시지는 `[backend said: ...]` 프레임으로 감싸고 제어문자 제거.
- **JWT Security** — 토큰은 `SecretStr`로 관리, 로그/repr에 노출 안 함. 24시간 만료, revocation 지원.
- **Strict Tool Inputs** — 모든 도구가 선언하지 않은 인자를 거부하고 JSON Schema에 `additionalProperties: false`를 노출.
- **Contract Drift Gate** — 사용 중인 REST 경로·메서드·필드를 OpenAPI fixture와 PR CI에서 검증하고, 설정 시 nightly에서 live 문서도 검증.
- **Connection Reuse** — stdio 서버 수명 동안 인증된 HTTP 연결 풀 하나를 재사용하고 종료 시 명시적으로 닫음.
- **Privacy-bounded Usage Measurement** — 도구 이름·상태·소요 시간만 크기 제한 큐로 전송. 인자·결과·토큰은 수집하지 않으며 `JIPHYEONJEON_USAGE_TELEMETRY=0`으로 끌 수 있음.
- **Stdio JSON-RPC** — 모든 로그는 stderr로, stdout은 JSON-RPC만 → Claude Code 통신 간섭 없음.

---

## Architecture

```
Claude Code (stdio)
        │
        ↓ (JSON-RPC)
  jiphyeonjeon-agent server
  (FastMCP 1.0, async)
        │
        ↓ (httpx + Bearer JWT)
  집현전 FastAPI
  (https://jiphyeonjeon.kr — default;
   localhost:8000 for self-hosting)
```

부트스트랩 순서:

1. **Config Load** — `JIPHYEONJEON_TOKEN` + `JIPHYEONJEON_BASE_URL` env 읽기
2. **Capability Probe** — `GET /api/version` 호출로 지원 도구 확인
3. **Tool Registration** — 동적으로 지원 도구만 등록
4. **Server Run** — `mcp.run()` (stdio 선택) → Claude Code 연결 대기

---

## Tech Stack

| Layer | Technologies |
|-------|-------------|
| **Agent Runtime** | `mcp[cli]>=1.30.0,<2` with FastMCP |
| **HTTP Client** | `httpx>=0.27.0` (async) |
| **Config & Secrets** | `pydantic-settings>=2.3.0` with `SecretStr` |
| **Validation** | `pydantic>=2.7.0` (v2 strict) |
| **Transport** | stdio (SSE/HTTP roadmap) |
| **Dev Tooling** | `uv` (package manager), `ruff` (lint/format), `mypy` (strict type check) |
| **Testing** | `pytest>=8.0.0`, `pytest-asyncio>=0.23.0`, `respx>=0.21.0` (mock httpx) |
| **Distribution** | `uv build`, `uvx` compatible |

---

## Environment Variables

| 변수 | 필수 | 설명 |
|------|------|------|
| `JIPHYEONJEON_TOKEN` | Yes | JWT Bearer token (from `POST /api/auth/login`) |
| `JIPHYEONJEON_BASE_URL` | No | 집현전 FastAPI 주소 (기본: `https://jiphyeonjeon.kr`, 자체 호스팅 개발자만 `http://localhost:8000`) |
| `JIPHYEONJEON_TIMEOUT` | No | 요청 타임아웃 초 (기본: `30.0`, 검색은 90 권장) |
| `JIPHYEONJEON_VERIFY_SSL` | No | TLS 인증서 검증 (기본: `true`, 로컬 자체 서명만 false) |
| `JIPHYEONJEON_AUTO_UPDATE_CHECK` | No | 시작 시 GitHub Releases 에서 새 버전 확인 (기본: `true`, `0` 으로 비활성화). 알림만 — 자동 업데이트 아님 |
| `JIPHYEONJEON_USAGE_TELEMETRY` | No | 도구 이름·결과 상태·소요 시간과 요청 연결용 invocation 메타데이터 전송 (기본: `true`, `0` 으로 비활성화). 인자·결과·토큰·사용자 ID는 전송하지 않음 |
| `JIPHYEONJEON_SCOPE` | No | Claude Code MCP 등록 스코프 (기본: `user`) |

---

## Tool Catalog (상세)

각 도구의 파라미터 및 반환값:

### search_papers
- **params**: `query` (필수, min 1자), `max_results` (1-50, 기본 10), `sources` (arxiv/google_scholar/openalex/dblp/connected_papers/openalex_korean, 선택), `year_start` (int, 선택), `year_end` (int, 선택), `author` (저자 필터, 선택), `sort_by` (relevance/submittedDate/lastUpdatedDate, 선택), `criteria` (논문이 충족해야 할 조건 구절, 최대 8개, 선택), `fast_mode` (bool, 기본 true)
- `criteria`는 가져온 후보의 순서만 바꾸고 후보를 거르지 않습니다. `criteria`가 순서에 반영됐는지는 `criteria_applied`로 알려 줍니다. 날짜순 정렬, 결과 없음, 시간 초과나 순위 계산 실패, 이 필드를 모르는 구버전 백엔드 같은 경우 false입니다.
- 정확한 제목(큰따옴표), arXiv ID, DOI를 `query`로 주면 주제 검색 대신 해당 논문을 바로 찾습니다.
- **returns**: `{papers: [중복 제거된 논문], total, by_source, answer_brief, query_analysis, degraded, query_hash, cache_hit, ...}`. 기본 검색 결과 객체는 `add_bookmark(paper=...)`로 바로 전달 가능.
- `answer_brief`에는 결과 편수, 발표 연도 범위와 연도·인용 수가 확인된 편수, 비교 행이 있습니다. `rows[].paper_index`는 `papers`의 0부터 시작하는 위치입니다. `_rank`가 있으면 출처를 가로질러 순서를 복원하고 중복을 제거합니다.
- 같은 검색 결과에서 출처와 발표 연도가 같고 인용 수가 확인된 논문이 3편 이상이면 `comparison`에 해당 집단의 표본 수, 중앙값, 개별 인용 수와 중앙값의 차이를 제공합니다. 미제공 값은 `null`이며, DBLP와 arXiv의 기본값 0도 제외합니다.

### get_paper
- **params**: `paper_id` (새 형식 arXiv id 또는 집현전 doc_id; URL 경로에 `/`가 필요한 DOI/구형 arXiv id는 미지원)
- **returns**: `{title, authors, abstract, venue, year, pdf_url, ...}`

### start_review
- **params**: `paper_ids` (list, min 1), `num_researchers` (1-6, 기본 3), `fast_mode` (bool, 기본 true)
- **returns**: `{session_id: str, status: str}`

### get_review_status
- **params**: `session_id` (from start_review)
- **returns**: `{session_id, status: "processing"|"completed"|"failed", progress: str|null, report_available: bool}`

### get_review_report
- **params**: `session_id` (완료된 리뷰 세션)
- **returns**: `{session_id, report_markdown, report_json, verification_stats, answer_brief, ...}`
- 검증한 주장이 있으면 같은 세션의 `GET /api/deep-review/verification/{session_id}`에서 근거를 조회합니다. `answer_brief`는 백엔드가 확인한 수치 주장(`metrics`), 비교 주장(`comparisons`), 반박·부분 확인·미확인 주장(`cautions`)을 각각 최대 3개까지 제공합니다.
- `evidence_status`는 세부 조회 성공 시 `available`, 검증 통계가 없거나 주장이 0건이면 `not_reported`, 조회 실패 또는 2초 초과 시 `unavailable`입니다. 개별 근거가 없어도 원래 보고서를 반환합니다.

### list_bookmarks
- **params**: none
- **returns**: `{bookmarks: [{id, title, topic, tags, created_at, ...}]}`

### add_bookmark
- **params**: `paper` (`search_papers` 결과 객체, 권장), `paper_id` (선택, indexed paper auto-resolve) 또는 `title` + `authors` + `year` + `venue` + `arxiv_id` + `doi` (direct metadata), `topic` (기본 "Claude Agent"), `tags`, `context` (선택)
- **returns**: `{bookmark: {id, title, ...}}`

### remove_bookmark
- **params**: `bookmark_id`
- **returns**: `{deleted: true, bookmark_id, raw}`

### create_curriculum
- **params**: `topic` (필수), `difficulty` (beginner/intermediate/advanced, 기본 intermediate), `num_modules` (2-15, 기본 5)
- **returns**: `{curriculum: {modules: [{week, title, papers, goals, ...}]}}`

### explore_related
- **params**: `bookmark_id`, `depth` (1-3, 기본 2), `max_per_direction` (1-30, 기본 10)
- **returns**: `{graph: {nodes: [...], edges: [...]}}`

### generate_figure
- **params**: `method_text` (min 10자), `paper_title` (선택), `optimize_iterations` (1-10, 기본 1)
- **returns**: `{success: bool, svg_content: str, figure_png_b64: str (optional), error: str (optional)}`

### check_blog_draft
- **params**: `content` (markdown, min 10자), `category` (`paper-review` 또는 `engineering`)
- **returns**: `{ready, citability_warnings}`; HTTP 저장을 수행하지 않음

### create_blog_draft
- **params**: `title` (1-300자), `content` (markdown, min 10자), `excerpt`, `tags`, `thumbnail_url`, `category`, `allow_citability_warnings` (기본 `false`)
- **returns**: 생성된 비공개 초안; paper-review 사전 검증 실패 시 저장 전에 중단

### update_blog_draft
- **params**: `post_id`, 변경할 `title/content/excerpt/tags/thumbnail_url/slug/category`, `allow_citability_warnings`
- **returns**: 수정된 초안; `published=false`를 강제하여 게시하지 않음

---

## Project Layout

```
src/jiphyeonjeon_mcp/
  __init__.py          Package marker
  server.py            FastMCP instance + main() entry point
  client.py            JiphyeonjeonClient (httpx + JWT auth + error translation)
  auth.py              401/404/429/403 → McpError translation layer
  config.py            pydantic-settings env loader (SecretStr JWT)
  capability.py        GET /api/version → dynamic tool set negotiation
  validators.py        Path traversal defense, id validation
  tools/               One module per domain
    __init__.py          register_all() orchestrator
    search.py            search_papers
    papers.py            get_paper
    review.py            start_review, get_review_status, get_review_report
    bookmarks.py         list_bookmarks, add_bookmark, remove_bookmark
    curriculum.py        create_curriculum
    explore.py           explore_related
    figure.py            generate_figure
    blog.py              check_blog_draft, create_blog_draft, update_blog_draft
  resources/           (planned) jh:// URI resource handlers

skills/                Claude Code skill files (trigger patterns + flows)
  jh-setup.md          Auto-install orchestrator
  jh-review-paper.md   Deep review workflow
  jh-build-curriculum.md
  jh-daily-digest.md   Bookmark-based briefing
  jh-explore.md        Citation graph explorer
  jh-draft-blog.md     Blog post generator

scripts/               CLI helpers
  setup.sh             One-shot install (credentials → JWT → MCP register → skills copy)
  smoke_stdio.py       Smoke test (stdio transport)
  e2e_live.py          End-to-end test vs live 집현전 backend
  check_openapi_contract.py  Semantic upstream REST contract gate
  check_upstream_source_contract.py  Nightly source fallback while OpenAPI is private

tests/unit/            Unit/regression tests
  test_auth.py         JWT + error translation
  test_client.py       httpx wrapper behavior
  test_capability.py    Capability probe + fallback
  test_tools.py         Tool contract verification
  test_tools_contract.py  Backend response shape checking
  test_validators.py    Path traversal + id validation

pyproject.toml         Project metadata, dependencies, tool config
Makefile              Common targets (test, lint, typecheck, dev, install-skills)
CHANGELOG.md          Release notes
CLAUDE.md             Developer guidelines (stdio constraints, auth, local dev loop)
```

**참고**: Python 패키지 폴더명이 `jiphyeonjeon_mcp`로 남아있는 것은 PyPI 패키지명/CLI 엔트리포인트(`jiphyeonjeon-mcp`) 및 import 경로와의 일관성 유지를 위함입니다.

---

## Testing

### Unit Tests

```bash
uv run pytest tests/unit/ -v
```

96개 테스트가 auth, client lifecycle, capability, validators, strict tool schema,
REST/OpenAPI contract, 블로그 preflight/update를 커버합니다.

OpenAPI 계약 fixture만 별도로 검증하려면:

```bash
uv run python scripts/check_openapi_contract.py tests/fixtures/upstream-openapi-contract.json
```

### Smoke Test (stdio transport)

```bash
python scripts/smoke_stdio.py
```

stdin/stdout JSON-RPC가 제대로 작동하는지 확인.

### End-to-End (live backend)

```bash
JIPHYEONJEON_TOKEN=<dedicated-test-jwt> uv run python scripts/e2e_live.py
```

기본 실행은 읽기와 예상된 거부만 검증합니다. 북마크 생성/정리까지 검증하려면
`JIPHYEONJEON_LIVE_WRITE_TESTS=1`을 명시합니다. GitHub nightly는
`JIPHYEONJEON_E2E_TOKEN` secret이 있을 때만 live stdio E2E를 실행하고,
`JIPHYEONJEON_OPENAPI_URL` repository variable이 있을 때만 live 계약을 검사합니다.
공개 OpenAPI가 없어도 nightly는 상위 `PaperReview` 소스를 AST로 추출해 같은 계약을 검사합니다.

---

## Security Notes

- **JWT는 환경변수로만** — 명령어 인자·설정 파일에 노출 금지
- **SecretStr** — 토큰은 로그/traceback에서 자동 마스킹
- **24시간 만료** — 집현전에서 JWT 발급 시 default 만료 시간, 필요 시 연장 가능
- **Path traversal defense** — 모든 `{id}` URL 파라미터는 정규식 검증
- **Prompt-injection framing** — 백엔드 에러는 사용자 메시지 컨테이닝으로 격리
- **stdout 보호** — 모든 로그는 stderr로, stdout은 JSON-RPC만 → Claude와의 통신 안전 보장

---

## Roadmap

### v0.1.10
- 공개 리뷰 261편에서 연구 질문, 방법, 평가, 한계에 관한 해설을 찾고 원문 대조가 필요한 리뷰를 작업별로 조회한다.
- [대조 범위](./docs/review-evidence-coverage.md)는 32편, 971개 셀이다. 한 칸에 두 지표가 있으면 [비교할 지표](./docs/research-decisions.md)를 지정한다.

### v0.1.9
- 반복 행과 불확실성 표의 원문 위치를 복원하고 대조가 끝난 21편의 755개 셀을 지원한다.
- 검토가 필요한 자료는 `outcome`, 표기 형식은 `table_kind`로 찾을 수 있다.

### v0.1.8
- 원문 대조, 실험 조건별 비교, 공개 리뷰 색인과 연구 판단 기록

### v0.1.7
- 14 tools + 8 skills
- JWT 패스스루 인증
- stdio transport
- fail-closed capability negotiation + 보수적 fallback
- OpenAPI 계약 drift CI + nightly live E2E
- strict tool arguments + 공유 HTTP connection pool
- 인자·결과를 수집하지 않는 fail-open MCP 사용 측정 + 명시적 opt-out
- 의도를 인자로 전달하는 검색(`author`·`sort_by`·`criteria`), 답변용 핵심 지표(`answer_brief`), `/jh:find-papers` 스킬

### v0.2.0 (예정)
- PAT (Personal Access Token) 지원 — 장기 만료 토큰 옵션
- HTTP transport 추가
- Resource handlers (jh:// URIs)

### v1.0.0 (장기)
- OAuth 2.1 + refresh token
- claude.ai remote connector (웹 기반 MCP)
- 커리큘럼 share link 통합

---

## Contributing

Issues, PRs 환영합니다. [CLAUDE.md](./CLAUDE.md) 참조 — 코딩 컨벤션, 테스트 규칙, 커밋 메시지 형식 포함.

코딩 컨벤션:
- Python 3.12, type hints required (mypy strict)
- `async def` for all tool handlers
- 한국어 커밋 메시지 허용
- ruff format + lint (line-length 100)

---

## References

- [Model Context Protocol Spec](https://modelcontextprotocol.io/) (v0.1)
- [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python)
- [Jiphyeonjeon (PaperReviewAgent)](https://github.com/KimJiSeong1994/PaperReview)
- [FastMCP](https://github.com/jlowin/fastmcp)

---

## License

[Apache License 2.0](./LICENSE)
