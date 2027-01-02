<div align="center">
  <h1>jiphyeonjeon-agent</h1>

  <p><strong>OpenAI Codex와 Claude Code에서 쓰는 집현전 MCP · 논문 검색, 근거 비교, 딥리뷰</strong></p>

  [![CI](https://img.shields.io/github/actions/workflow/status/KimJiSeong1994/jiphyeonjeon-agent/ci.yml?branch=main&style=for-the-badge&label=CI)](https://github.com/KimJiSeong1994/jiphyeonjeon-agent/actions/workflows/ci.yml)
  [![License](https://img.shields.io/badge/License-Apache_2.0-green?style=for-the-badge)](./LICENSE)
  [![Python](https://img.shields.io/badge/Python-3.12-3776ab?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
  [![Codex Compatible](https://img.shields.io/badge/Codex-Compatible-222222?style=for-the-badge)](https://developers.openai.com/codex/mcp)
  [![Claude Code Compatible](https://img.shields.io/badge/Claude_Code-Compatible-blue?style=for-the-badge)](https://claude.ai)
  [![Release](https://img.shields.io/github/v/release/KimJiSeong1994/jiphyeonjeon-agent?include_prereleases&style=for-the-badge)](https://github.com/KimJiSeong1994/jiphyeonjeon-agent/releases)
</div>

<!-- mcp-name: io.github.KimJiSeong1994/jiphyeonjeon-agent -->

---

**Jiphyeonjeon (집현전) is an MCP server for OpenAI Codex, Claude Code, and other MCP clients.** Search bundled reviews and compare reported results offline. Sign in to search six academic sources, run deep reviews, explore citation graphs, and build study plans.

The project takes its name from the Hall of Worthies, a royal research institute in Joseon Korea.

## 집현전으로 할 수 있는 일

- **로그인 없이 근거 비교** — 공개 리뷰 261편을 기기에서 검색하고, 실험 조건과 지표가 같은 수치를 비교합니다. 기본 비교에는 원문과 대조한 셀만 사용합니다.
- **로그인 후 논문 검색과 딥리뷰** — arXiv, Google Scholar, OpenAlex, DBLP, Connected Papers, OpenAlex Korean에서 논문을 찾고, 관심 논문을 북마크하거나 인용 관계와 학습 순서를 살펴볼 수 있습니다.

Codex와 Claude Code에서 같은 스킬 11개를 사용할 수 있습니다. 오프라인에서는 도구 2개를 사용하고, 로그인하면 서버가 지원하는 기능에 따라 최대 35개를 사용할 수 있습니다.

> 집현전에서 GFM-RAG와 ColBERTv2의 HotpotQA 검색 결과를 비교해 줘. 상위 2개와 5개에서 재현율 차이가 어떻게 달라져?

[비교 예시](./docs/research-decisions.md) · [원문 대조 범위](./docs/review-evidence-coverage.md)

---

## Quick Start

### Codex와 Claude Code에 설치하기

[uv](https://docs.astral.sh/uv/)와 사용할 클라이언트의 CLI를 준비하세요. macOS 또는 Linux 터미널에서 저장소를 내려받습니다. 이미 있다면 저장소 루트에서 시작하세요.

```bash
git clone https://github.com/KimJiSeong1994/jiphyeonjeon-agent.git ~/jiphyeonjeon-agent
cd ~/jiphyeonjeon-agent
```

원하는 설치 명령 **하나**를 선택하세요. 같은 클라이언트에 다시 설치하면 기존 `jiphyeonjeon` 등록이 선택한 모드로 바뀝니다.

| 대상 | 명령 |
|---|---|
| Codex에서 로그인 없이 리뷰 검색·비교 | `bash scripts/setup.sh --client codex --offline` |
| Codex에서 계정 도구 사용 | `bash scripts/setup.sh --client codex` |
| Claude Code만 설치 | `bash scripts/setup.sh` |
| 두 클라이언트에 같은 계정으로 설치 | `bash scripts/setup.sh --client both` |

- **오프라인 모드**는 설치 후 네트워크 연결 없이 `search_review_knowledge`와 `compare_papers`를 사용합니다. 리뷰 261편에서 공개 해설과 대조된 표를 찾을 수 있습니다. 개인 리뷰 세션은 사용할 수 없습니다. `--offline`은 Claude Code와 두 클라이언트 동시 설치에도 쓸 수 있습니다. 최초 설치에서는 uv가 필요한 패키지를 내려받을 수 있습니다.
- **계정 모드**는 터미널에서 로그인하거나 미리 설정된 `JIPHYEONJEON_TOKEN`을 사용합니다. 온라인 논문 검색·상세 조회·딥리뷰와 북마크 등 서버가 제공하는 최대 35개 도구가 등록됩니다. 비밀번호나 토큰은 대화에 입력하지 마세요. 인증이 만료되면 해당 클라이언트의 계정 설치 명령을 다시 실행하세요.
- 설치 명령은 현재 저장소의 Python 실행 파일을 등록합니다. 저장소를 이동했을 때도 다시 설치하세요. 별도 `CODEX_HOME`을 사용하는 앱은 터미널과 설정 위치가 다를 수 있습니다. 해당 프로필에서 설치하고 확인하세요.

### Codex에서 확인하기

```bash
codex mcp get jiphyeonjeon
```

새 세션의 `/mcp`에서 연결을 확인하고 “집현전에서 GFM-RAG의 HotpotQA R@2를 ColBERTv2와 비교해 줘”라고 요청하세요. 번들 표에서는 +13.6%p입니다. 계정 모드에서는 “집현전으로 GraphRAG 논문 세 편을 찾아 줘”도 사용할 수 있습니다.

[Codex의 MCP 설정](https://developers.openai.com/codex/mcp)은 CLI의 `codex mcp add`로 등록합니다. 수동으로 오프라인 도구만 등록하려면 환경을 준비한 뒤 아래 명령을 사용하세요.

```bash
uv sync --frozen
codex mcp add jiphyeonjeon -- "$PWD/.venv/bin/python" -I -m jiphyeonjeon_mcp --offline
```

Codex 스킬을 직접 선택할 때는 `$jh-research-decision`, `$jh-find-papers`처럼 입력하세요. [Codex 사용자 스킬](https://developers.openai.com/codex/skills)은 `~/.agents/skills`, Claude Code 스킬은 `~/.claude/skills`에 설치됩니다. 업데이트는 깨끗한 main 브랜치에서 `bash scripts/update.sh --client codex`를 실행합니다. 두 곳을 갱신할 때는 `--client both`를 사용하세요.

---

## Features

### Tools (최대 35개)

[Graph Agentic RAG 사용법과 검증 결과](docs/graph-agentic-rag.md)에서 공개 논문 심층 탐색과 KCI 인용 추적, 공개 리뷰의 같은 표 기준선 재조회 방법을 확인할 수 있습니다. 온라인 탐색 도구 두 개는 서버가 `graph_agentic`을 제공할 때만 표시됩니다.

| Tool | What it does | 집현전 엔드포인트 |
|------|------------|-------------------|
| `search_papers` | 키워드로 논문 검색 (6개 소스) | `POST /api/search` |
| `search_graph_papers` | 공개 질문을 바탕으로 검색·그래프 탐색을 선택하고 초록 발췌 반환 | `POST /api/deep-search` |
| `trace_kci_citations` | 국내 논문의 선행·후속 인용 경로와 일치하는 제목·초록 확인 | `POST /api/search/kci-citations` |
| `get_paper` | 단일 논문 메타데이터 조회 | `GET /api/papers/{id}` |
| `start_review` | 논문 딥리뷰 시작 (비동기 → session_id) | `POST /api/deep-review` |
| `get_review_status` | 리뷰 진행 상태 폴링 | `GET /api/deep-review/status/{id}` |
| `get_review_report` | 완료된 리뷰 보고서 조회 | `GET /api/deep-review/report/{id}` |
| `get_review_evidence` | 세션의 주장·반박·표 위치와 검증 방법을 페이지별로 조회 | `GET /api/deep-review/verification/{id}` |
| `search_review_knowledge` | 발행 리뷰와 연결된 자료·표 검색 | 패키지 내 공개 색인 |
| `compare_papers` | 출처에서 수치를 읽고 조건별 차이와 실험 기준 산출 | 공개 색인 또는 세션 근거 조회 |
| `get_research_project` | 내 프로젝트 목록 또는 지정 프로젝트 기록 | `GET /api/me/research-projects` |
| `record_research_decision` | 새 프로젝트 생성 또는 판단·실험 결과 추가 | `POST /api/me/research-projects`, `PUT /api/me/research-projects/{id}` |
| `get_project_workspace` | 개인 근거표와 리비전 조회 | `GET /api/me/research-projects/{id}/workspace` |
| `query_project_evidence` | 1~4개 자료에서 발췌·표 찾기 | `POST /api/me/research-projects/{id}/workspace/query` |
| `save_project_evidence` | 요청한 근거·계획·판단 저장 | `PUT /api/me/research-projects/{id}/workspace` |
| `get_project_experiments` | 실행 상태 조회, 요청 시 후보별 결과와 확인 평가 조회 | `GET /api/me/research-projects/{id}/workspace/agent/runs` |
| `get_project_benchmarks` | 검색 실측 상태 조회, 요청 시 통계·가설·사용량 조회 | `GET /api/me/research-projects/{id}/workspace/agent/benchmarks` |
| `plan_project_research` | 지정한 근거·측정·실측을 점검해 다음 연구 작업과 보류 사유를 제안 | `POST /api/me/research-projects/{id}/workspace/agent/workflow` |
| `check_project_argument` | 명제 논증의 귀결·반례·전제 모순과 Lean 검증 상태 확인 | `POST /api/me/research-projects/{id}/workspace/agent/logic/check` |
| `get_project_proposals` | 프로젝트의 제안 목록, 요청 시 상세 내용 조회 | `GET /api/me/research-projects/{id}/workspace/agent` |
| `propose_project_experiment` | 두 근거로 실험설계 제안 생성, 웹에서 승인 | `POST /api/me/research-projects/{id}/workspace/agent/review` |
| `get_project_manuscript` | 원고 기록, 주장, 누락 점검, 검토 회차와 투고 점검표 조회 | `GET /api/me/research-projects/{id}/manuscript` |
| `read_manuscript_pages` | 연결된 원고 본문을 한 번에 1~5쪽 조회 | `GET /api/documents/{id}/pages/{page}` |
| `get_review_rubric` | 지도 검토·동료 심사 역할별 점검 기준, 비판을 인정할 조건과 출처 조회 | `GET /api/me/research-projects/{id}/manuscript/rubric` |
| `save_project_manuscript` | 요청한 원고 파일의 본문을 올리고 주장과 저자 근거(`support`), 익명 심사 여부(`blind`), 점검표·지적 대응 저장. 숨김 폴더와 링크 파일은 거부 | `POST /api/documents`, `PUT /api/me/research-projects/{id}/manuscript` |
| `save_manuscript_review` | 에이전트가 원고 문장을 인용해 쓴 AI 검토 한 회차 저장 | `POST /api/me/research-projects/{id}/manuscript/rounds` |
| `list_bookmarks` | 내 북마크 목록 | `GET /api/bookmarks` |
| `add_bookmark` | 논문을 북마크 (metadata 직접 지정 가능) | `POST /api/bookmarks/from-paper` |
| `remove_bookmark` | 북마크 삭제 | `DELETE /api/bookmarks/{id}` |
| `create_curriculum` | 주제별 학습 커리큘럼 생성 | `POST /api/curricula/generate` |
| `explore_related` | 인용 그래프 탐색 (cite/cited-by) | `POST /api/bookmarks/{id}/citation-tree` |
| `generate_figure` | 방법론 텍스트 → SVG 다이어그램 | `POST /api/autofigure/method-to-svg` |
| `check_blog_draft` | 블로그 초안 사전 검증 (저장 없음) | 로컬 검증 |
| `create_blog_draft` | 블로그 초안 작성 (admin 권한) | `POST /api/blog/posts` |
| `update_blog_draft` | 기존 블로그 초안 부분 수정 (항상 비공개 유지) | `PUT /api/blog/posts/{id}` |

### Skills (11)

스킬은 여러 도구를 조합해 복잡한 워크플로우를 자동 실행합니다. `make install-skills`로 설치하면 트리거 키워드가 자동 인식됩니다.

| 스킬 | 트리거 | 흐름 |
|------|-------|------|
| `/jh:setup` | "집현전 agent 설치", "jiphyeonjeon setup" | 클라이언트와 모드 선택 → MCP 등록 → 스킬 복사 |
| `/jh:review-paper` | "딥리뷰", "deep review", "review this paper" | search → start_review → 폴링 → 리뷰 표시 |
| `/jh:research-decision` | "적용할 방법을 비교하고 실험을 설계해줘" | 근거 조회 → 비교 조건 확인 → 실험 설계 → 요청 시 기록 |
| `/jh:advisor-review` | "지도교수처럼 봐줘", "초안 검토해줘", "연구 계획 점검" | 원고·기록·근거 파일 읽기 → 역할별 검토(연구 질문, 방법, 글) → 종합 → 확인 후 AI 지도 검토로 저장 |
| `/jh:peer-review` | "동료 심사", "투고 전 심사", "반영 점검", "심사 의견 정리" | 역할별 독립 심사 → 심사위원장 종합 → 확인 후 AI 동료 심사로 저장. 고친 원고의 반영 점검과 투고처 심사 의견 기록도 지원 |
| `/jh:find-papers` | "논문 찾아줘", "find papers", "이런 조건의 논문" | 조건 정리 → 검색 → 조건별 확인 → 부족하면 재검색(최대 3회) |
| `/jh:build-curriculum` | "커리큘럼", "study plan", "학습 경로" | 주제·난이도 입력 → 커리큘럼 생성 |
| `/jh:daily-digest` | "오늘 논문", "digest", "브리핑", "daily update" | 북마크 기반 일일 브리핑 생성 |
| `/jh:explore` | "관련 논문", "citation tree", "more like this" | 특정 논문 주변 인용 그래프 탐색 |
| `/jh:draft-blog` | "블로그 초안", "blog draft", "post draft" | 여러 논문 기반 블로그 포스트 작성 |
| `/jh:update` | "집현전 업데이트", "jiphyeonjeon update" | 안전한 in-place 업데이트 + 스킬 재설치 |

스킬 설치:

```bash
make install-skills CLIENT=codex  # Codex
make install-skills               # Claude Code
make install-skills CLIENT=both   # 두 클라이언트
```

### 연구 근거표

서버가 `research_discovery`를 제공하고 사용자가 의미 검색을 요청하면 `query_project_evidence`에 `semantic=true`를 지정할 수 있습니다. 선택한 자료 1~4건에서 근거를 찾고 실제 검색 방식과 단어 검색으로 전환한 사유를 알려 줍니다. 기본값은 단어 검색입니다.

서버가 프로젝트·근거표·연구 에이전트와 `research_workflow`를 함께 지원하면 `plan_project_research`로 다음 연구 작업을 검토할 수 있습니다. 선택한 근거와 현재 판본을 대조하고, 필요하면 지정한 측정 결과와 실측 기준도 확인합니다. 외부 모델을 호출하거나 저장하지 않으며, 실제 자료 추가와 제안 승인은 웹에서 검토합니다. [연구 흐름 사용법](./docs/research-workspace.md#연구-흐름-점검)

서버가 `research_projects`와 `research_manuscript`를 지원하면 원고 도구 5개를 추가로 등록합니다. 에이전트가 원고와 점검 기준을 읽고 작성한 검토를 저장하며, 서버는 인용한 문장이 원고에 있는지 확인합니다. 로컬 파일은 사용자가 지정한 `.md`, `.tex`, `.txt` 원고만 읽고 본문을 사용자의 집현전 계정에 올립니다. [원고 검토 사용법](./docs/research-workspace.md#원고-검토)

서버가 `research_projects`, `project_evidence`, `research_agent`를 모두 지원하면 실험 제안 도구 2개를 추가로 등록합니다. 저장한 두 근거의 키와 근거표 리비전으로 초안을 만듭니다. 승인과 기각은 웹에서 진행합니다. 제안 과정에서 MCP가 외부 모델에 자료를 전송하거나 기존 측정값을 수정하지 않습니다.

위 세 기능과 `research_search`를 지원하는 서버에서는 `get_project_experiments`로 실험 진행 상태를 확인할 수 있습니다. 후보별 결과와 확인 평가를 요청할 때만 상세 조회를 사용합니다. 파일 등록, 실행 승인과 중지는 웹에서 진행합니다.

반복 실험 기능과 `research_validation`을 지원하면 `get_project_benchmarks`로 검색 실측 상태를 확인할 수 있습니다. 사용자가 결과를 요청했을 때만 상세 조회를 사용합니다. 외부 전송·비용 승인과 실행 제어는 웹에서 진행합니다.

통합 검색 실측에서는 BM25+ 대비 지정 정답 1위 정확도를 주 지표로 사용합니다. [순위별 진단과 기존 E5 재정렬 비교](./docs/research-workspace.md#검색-실측-조회)는 보조 결과로 구분합니다.

서버가 프로젝트·근거표·연구 제안과 `research_logic`을 지원하면 [논증 검사](./docs/research-workspace.md#논증-검사)를 사용할 수 있습니다. 명시한 전제가 결론을 보장하는지 검사하고 반례를 보여 줍니다. 서버가 Lean을 실행해 확인한 경우에만 `lean_status=verified`가 표시됩니다. 실험의 재현성이나 전제의 사실성은 따로 확인합니다.

`research_projects`와 `project_evidence`를 모두 지원하는 서버에서는 웹의 **내 연구 → 프로젝트 → 연구 근거표**와 MCP에서 같은 근거와 판단을 확인합니다. [사용법과 보관 범위](./docs/research-workspace.md) · [제품 전략과 벤치마크 검토](./docs/strategy/research-workspace-2027-01.md)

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

- **Capability Negotiation** — `GET /api/version`의 성공 응답을 그대로 따르고 최소 MCP 버전을 검증. 프로브 실패·구형 서버는 계정 읽기 도구 2개(`search_papers`, `get_paper`)만 보수적으로 등록.
- **Path Traversal Defense** — 모든 URL 내 id는 정규식 검증 (`[a-zA-Z0-9\-_.:]` 범위, 최대 200자).
- **Prompt-Injection Framing** — 백엔드 에러 메시지는 `[backend said: ...]` 프레임으로 감싸고 제어문자 제거.
- **JWT Security** — 토큰은 `SecretStr`로 관리, 로그/repr에 노출 안 함. 24시간 만료, revocation 지원.
- **Strict Tool Inputs** — 모든 도구가 선언하지 않은 인자를 거부하고 JSON Schema에 `additionalProperties: false`를 노출.
- **Contract Drift Gate** — 사용 중인 REST 경로·메서드·필드를 OpenAPI fixture와 PR CI에서 검증하고, 설정 시 nightly에서 live 문서도 검증.
- **Connection Reuse** — stdio 서버 수명 동안 인증된 HTTP 연결 풀 하나를 재사용하고 종료 시 명시적으로 닫음.
- **Privacy-bounded Usage Measurement** — 도구 이름·상태·소요 시간만 크기 제한 큐로 전송. 인자·결과·토큰은 수집하지 않으며 `JIPHYEONJEON_USAGE_TELEMETRY=0`으로 끌 수 있음.
- **Stdio JSON-RPC** — 모든 로그는 stderr로, stdout은 JSON-RPC만 → MCP 통신 간섭 없음.

---

## Architecture

```
Codex / Claude Code (stdio)
        │
        ↓ (JSON-RPC)
  jiphyeonjeon-agent server
  (FastMCP, async)
        │
        ↓ (httpx + Bearer JWT)
  집현전 FastAPI
  (https://jiphyeonjeon.kr — default;
   localhost:8000 for self-hosting)
```

오프라인 모드에서는 로컬 색인만 열며 API 요청·사용량 전송·버전 확인을 수행하지 않습니다. 계정 모드의 시작 순서는 다음과 같습니다.

1. **Config Load** — 설치된 계정 파일 또는 기존 환경변수 읽기
2. **Capability Probe** — `GET /api/version` 호출로 지원 도구 확인
3. **Tool Registration** — 동적으로 지원 도구만 등록
4. **Server Run** — `mcp.run()` (stdio 선택) → MCP 클라이언트 연결 대기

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
| `JIPHYEONJEON_TOKEN` | 계정 모드 직접 실행 시 | 기존 환경변수 방식의 JWT. 설치 시 설정돼 있으면 로그인 입력 생략 |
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

skills/                Codex and Claude Code skill sources
  jh-setup.md          Auto-install orchestrator
  jh-review-paper.md   Deep review workflow
  jh-build-curriculum.md
  jh-daily-digest.md   Bookmark-based briefing
  jh-explore.md        Citation graph explorer
  jh-draft-blog.md     Blog post generator

scripts/               CLI helpers
  setup.sh             Sync the checkout and launch the client installer
  setup_client.py      Select client and register stdio in account or offline mode
  install-skills.sh    Install the selected client’s skill files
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

설치 대상 분리, 오프라인 동작, 계정 파일 권한, 도구 스키마 및 API 계약을 검사합니다. [로컬 통합 검증](./docs/research-decision-validation.md)에서 `JH_TEST_CODEX=1`을 추가하면 임시 홈의 Codex 앱 서버로 두 모드를 검사합니다.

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

- **계정 정보** — 설치 시 토큰과 서버 주소를 `~/.config/jiphyeonjeon-mcp/` 아래 클라이언트별 사용자 전용 파일(0600)에 평문으로 저장합니다. 클라이언트 설정에는 파일 경로만 전달합니다. 오프라인 설치는 계정 파일을 읽거나 만들지 않습니다. 기존에 만든 계정 파일은 모드를 전환해도 남습니다.
- **SecretStr** — 토큰은 로그/traceback에서 자동 마스킹
- **24시간 만료** — 집현전에서 JWT 발급 시 default 만료 시간, 필요 시 연장 가능
- **Path traversal defense** — 모든 `{id}` URL 파라미터는 정규식 검증
- **Prompt-injection framing** — 백엔드 에러는 사용자 메시지 컨테이닝으로 격리
- **stdout 보호** — 모든 로그는 stderr로, stdout은 JSON-RPC만 → MCP 클라이언트와 통신

---

## Roadmap

### v0.1.15
- [원고 검토](./docs/research-workspace.md#원고-검토): 프로젝트에 원고를 올리고 `/jh:advisor-review`(지도 검토)와 `/jh:peer-review`(동료 심사, 반영 점검, 투고처 심사 의견 기록)로 검토 회차를 남긴다.
- 지원 서버에서 원고 도구 5개가 등록된다. 검토 의견은 사용자의 에이전트가 쓰고, 서버는 인용문이 원고에 그대로 있는 지적만 저장한다.
- 검토 기록과 심사 답변서 내보내기, 투고 점검은 웹의 원고 검토대에서 한다.

### v0.1.14
- [연구 에이전트](./docs/research-workspace.md)로 프로젝트 근거 검색과 수치 비교, 실험 설계 검토와 실측 기준 검산을 한 흐름으로 연결한다.
- 지원 서버에서 `plan_project_research`가 등록된다. 기본 응답은 상태와 다음 작업 중심이며 발췌와 측정값은 요청한 경우에만 조회한다.
- 노트에 근거를 담거나 제안을 등록하고 적용할 때는 웹에서 각 작업을 직접 확인한다.

### v0.1.13
- 공개 질문으로 논문을 탐색하고 초록 발췌와 KCI 인용 경로를 확인합니다. 비교를 보류한 경우 같은 표의 검증된 기준선을 다시 찾을 수 있습니다.

### v0.1.12
- [연구 근거표](./docs/research-workspace.md)에서 실험 제안과 결과를 검토하고 가설의 논증을 확인한다. 지원 서버의 계정 모드에서 최대 27개 도구를 사용한다.
- 선택한 근거의 의미 검색을 요청하고 통합 검색 실측에서 기존 경로와 근접 순위 실험을 구분한다.
- [연구자 평가 준비](./docs/research-challenge.md)에 사용할 문항과 독립 검토 결과를 점검한다.

### v0.1.11
- [연구 근거표](./docs/research-workspace.md)에서 선택한 자료를 조회하고, 근거와 판단을 저장할 수 있다. 기본 조회에서는 개인 측정값과 실험 이력을 제외한다.
- Codex와 Claude Code에서 같은 프로젝트를 사용할 수 있다. 오프라인에서는 공개 리뷰 검색과 수치 비교를 지원한다.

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
