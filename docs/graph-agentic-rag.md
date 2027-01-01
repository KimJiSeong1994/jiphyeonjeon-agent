# Graph Agentic RAG 사용법과 검증 결과

2027년 1월 1일 · 근거 검증 v2 · 선택형 기능 · MCP 0.1.13

[최신 화면 개선과 검증 결과](strategy/graph-research-polish.md)에 질문 수정 후 읽기 위치 복원, 그래프만 다시 불러오는 방법과 화면별 JavaScript 요청량을 정리했다.

[화면 디자인 검토](strategy/graph-research-design.md)와 [변경 전후 비교](../artifacts/graph-agentic-rag-2027-01/design/compare.html)에서 결과를 읽고 문맥을 확인하는 흐름을 볼 수 있다. [검색 고도화 검증 보고서](strategy/graph-agentic-rag-v2-validation.md)에 한영 발췌 검사와 실제 KCI 자료에서 확인한 누락·지연 변화를 기록했다.

[연구 전략](strategy/graph-agentic-rag-2027-01.md)에서 선정한 국내 인용 탐색과 공개 리뷰 비교를 구현했다. 일반 심층 검색에서는 첫 검색에서 얻은 초록과 탐색 결과를 보고 다음 행동을 선택한다. 공개 질문만 대상으로 한다. 일반 검색과 프로젝트 기록은 기존 경로를 유지한다.

## 어떤 기능을 쓰면 되는가

| 목적 | 진입점 | 결과와 제한 |
|---|---|---|
| 공개 문헌을 여러 단계로 찾기 | 로그인 후 검색 결과·연구 대화의 심층 탐색 또는 `search_graph_papers` | 모델이 재검색, 선행·후속·유사 논문 조회, 종료를 고른다. 최종 근거는 초록에서 실제로 찾은 발췌문이다. |
| 한 KCI 논문의 인용 관계 확인 | KCI 논문 상세의 선행·후속 연구 버튼 또는 `trace_kci_citations` | 서버에 설치한 KCI 색인만 읽는다. 직접 인용과 간접 후보를 구분한다. 기본값은 DOI 매칭이다. |
| 서로 다른 리뷰의 비교가 보류된 경우 | `compare_papers`의 `recover_baseline=true` | 후보와 같은 검증 그룹에서 기준선 재조회를 한 번 시도한다. 기존 판정을 유지하고 대안만 따로 반환한다. 번들 자료로 오프라인에서도 동작한다. |

[휴대전화 근거 문맥](../artifacts/graph-agentic-rag-2027-01/polish/360-light-context.png) · [판단 보류](../artifacts/graph-agentic-rag-2027-01/polish/1300-light-review.png) · [주의 문장 필터](../artifacts/graph-agentic-rag-2027-01/polish/1300-light-filtered.png) · [어두운 테마](../artifacts/graph-agentic-rag-2027-01/polish/390-dark-context.png) · [KCI 상세 패널](../artifacts/graph-agentic-rag-2027-01/design/kci-light-panel.png). 화면 검사는 로컬 Chromium과 모의 응답을 사용했다.

### 공개 질문의 심층 검색

검색이 끝나면 전송한 질문에 해당하는 결과가 열린다. **주의 문장만**을 켜면 부정·불확실 표현이 있는 논문을 원래 번호로 볼 수 있다. 상단의 **질문 수정**에서 새 초안을 쓰고 **결과로 돌아가기**를 누르면 추가 요청 없이 직전 결과의 필터, 펼친 문맥과 읽던 위치가 복원된다. 재검색이 실패하거나 취소돼도 직전 결과로 돌아갈 수 있다. 창을 닫거나 계정이 바뀌면 임시 상태가 지워진다.

```json
{"query":"Which follow-up studies evaluated graph retrieval on multi-hop QA?", "max_results":6}
```

웹이나 MCP에서 심층 탐색을 선택하면 서버가 외부 학술 검색과 설정된 모델을 사용한다. 사적인 메모, 프로젝트 원문, 비공개 PDF를 넣지 않는다. 대화에서 연 입력란은 비어 있으며, 사용자가 입력한 질문만 전송한다. 서버에서 `POST /api/deep-search` 또는 `POST /api/deep-search-stream`에 `graph_agentic=true`, `save_papers=false`를 지정한다. 기존 검색 모드와 달리 추가 문맥이나 저장 요청을 받지 않는다.

- 처음에 arXiv와 OpenAlex의 결과를 교차해 최대 10편을 고른다. 이후 최대 두 번 더 텍스트 검색이나 그래프 이동을 한다. 텍스트 재검색에는 OpenAlex와 DBLP를 사용한다. 모델이 제안한 새 질의는 원 질문의 주제어를 유지하고 길이·형식 제한을 통과해야 한다.
- 그래프에서 관측한 후보의 번호만 선택할 수 있다. 논문 한 편에서 시작한 경로는 최대 2홉, 첫 검색 이후 추가 후보는 총 15편까지다. 중복 행동, 진전 없는 연속 두 단계, 시간 초과, 취소에서 멈춘다. 서버의 현재 요청 한도는 100초다. 모델의 행동 선택은 최대 두 번, 근거 발췌 요청은 한 번이다. 이 한도에 검색 공급자 내부 처리나 재정렬 비용까지 포함되지는 않는다.
- 질문에서 꼭 확인할 표현은 큰따옴표로 감싼다. 종료 시 표현이나 요청한 직접 인용 방향의 근거가 빠졌다면 남은 3단계 예산 안에서 한 번만 로컬 그래프를 추가 확인한다. 방향이 없으면 후속 인용부터 살핀다. 이때 새 검색어를 외부에 보내지 않는다.
- `papers[].result_key`로 `metadata.evidence[].paper_key`를 연결한다. v2는 초록마다 처음 32,000자 안에서 질문과 관련된 완전한 문장을 최대 500자까지 찾는다. 최대 6개 발췌 중 모델이 고른 최대 3개를 출처 키와 함께 반환한다. 인용은 해당 발췌와 정확히 일치해야 한다. `start`와 `end`는 0부터 세는 유니코드 코드포인트 위치로 끝 위치는 제외한다. 웹의 ‘초록 문맥과 탐색 경로’에서 원문 위치와 앞뒤 문맥을 확인할 수 있다.
- `answer_status=review_required`이면 `answer`가 비고 `review_reasons`에 보류 사유가 남는다. 부정·불확실 표현, 상반된 단서, 판본 충돌이나 명시한 조건 누락을 확인한다. `signal=unmarked`는 규칙에 걸리는 표현이 없다는 뜻이다. 초록만으로 실험 결과나 논문 판본을 확정하지 않는다.
- `metadata.trace`에는 행동, 단계별 신규 후보 수, 시간과 상태가 담긴다. `stop_reason`에서 종료 사유를 확인한다. `index_unavailable`·`unresolved_seed`는 색인이나 출발 논문 확인 실패다. 공급자가 빈 결과와 오류를 구분해 주지 않는 단계는 `empty_or_provider_failure`로 표시한다. `answer_status`가 `extractive`가 아니면 후보만 제시하고 답변을 단정하지 않는다.
- 그래프 경로의 `basis=index_candidate`는 탐색 단서다. 인용했다는 사실만으로 개선, 반박, 재현을 판정할 수 없다. 제목이 비슷한 문서를 병합하면서 다른 논문의 초록이 섞이지 않도록 이 모드에서는 판본 간 필드 병합을 생략한다.

### KCI 인용 추적

```json
{"kci_id":"ART001003149","direction":"citing","max_hops":2,"limit":5,"doi_only":true}
```

`citing`은 기준 논문을 인용한 후속 연구, `references`는 기준 논문이 인용한 선행 연구다. `query`에는 제목·초록에서 확인할 키워드를 선택적으로 넣는다. 첫 단계에서 요청한 수만큼 찾았으면 멈춘다. 부족하면 두 번째 단계를 진행한다. 각 단계는 누적 15개 후보 한도를 공유한다. 직접 인용만 필요하면 `max_hops=1`을 지정한다. `limit`은 1~6개다.

`direct`와 `indirect`는 별도 목록이다. 각 경로의 `citing → cited` 방향은 항상 인용한 논문에서 인용된 논문을 향한다. `doi_only=false`이면 제목·연도 매칭도 허용하므로 `how=title`은 추가 확인한다. 결과가 없는 `not_found`와 색인 실패 `unavailable`, 시간 초과 `timeout`, 취소 `cancelled`를 구분한다. 조회 범위는 로컬 색인에 한정된다.

키워드가 있고 직접 이웃이 15개를 넘으면 SQLite에서 최대 64개의 제목·초록을 대상으로 키워드 일치를 먼저 확인한다. 한도 초과 여부는 연결 한 건을 추가로 확인한다. `screened_direct`는 사전 선별한 수, `candidates_examined`는 실제로 원문 위치와 경로를 대조한 수다. `direct_pool_truncated=true`라면 직접 연결을 모두 확인하지 못했다.

### 공개 리뷰에서 조건이 맞는 기준선 찾기

```json
{
  "recover_baseline": true,
  "observations": [
    {"review_slug":"hipporag-neurobiologically-inspired-long-term-memory","line":176,"row":"HippoRAG (ColBERTv2)","column":"HotpotQA R@5"},
    {"review_slug":"gfm-rag","line":58,"row":"GFM-RAG (한 번 검색)","column":"HotpotQA","component":"R@5"}
  ]
}
```

번들 판본 `d4502ea`에서 원래 두 셀의 `comparisons[0].status`는 `not_comparable`이다. `recovery`는 [GFM-RAG 표 1](https://arxiv.org/html/2502.01113v3)에 함께 있는 단회 검색 두 방법의 77.7%와 87.1%를 확인해 조건부 +9.4%p를 반환한다. 논문 보고값의 차이이며 집현전의 측정값과 구분한다. 원래 기준선의 `review_blob`을 고정했거나 사용자가 명시한 조건과 충돌하면 대체하지 않는다. 두 공개 관측값만 지원하고 비공개·가상 비교와 복수 후보에는 적용하지 않는다.

## 서버 설치 범위와 복귀

1. [PaperReview #502](https://github.com/KimJiSeong1994/PaperReview/pull/502)가 포함된 웹과 서버를 함께 배포한다. 이 저장소의 MCP 클라이언트는 서버가 공개하는 기능 목록을 확인한 뒤 도구를 등록한다.
2. 서버 작업 디렉터리에 신뢰할 수 있는 공개 논문 그래프 `data/graph/paper_graph.pkl`과 KCI 색인 `KCI_DB_PATH`, 같은 판본의 `<KCI_DB_PATH>.cites.db`를 둔다. 기존 LightRAG는 `data/light_rag` 저장소를 사용한다. 새 도구를 열기 전 색인 범위와 공급자 사용 한도를 확인한다.
3. 서버의 `JH_GRAPH_AGENTIC_RAG=1`을 설정하고 재시작하면 `GET /api/version`이 `graph_agentic`을 알린다. 로그인 후 웹을 다시 열고 MCP를 다시 연결한다. 기본값은 꺼짐이다. 구형 서버와 오프라인 모드에서는 온라인 도구 두 개를 등록하지 않는다.
4. 온라인 탐색을 중지하려면 플래그를 끄고 서버를 재시작한다. 이전 클라이언트가 호출해도 서버가 새 경로를 거부한다. 이 플래그는 LightRAG 출처 정합성 수정과 오프라인 비교 옵션을 되돌리지는 않는다. 해당 부분을 되돌릴 때는 코드와 색인 판본을 함께 복구한다. 기존 색인을 덮어쓰거나 새로 생성하는 작업은 이번 검증에서 실행하지 않았다.

## v1 검증 기록

아래 수치는 비교 기준으로 남겨 둔 첫 구현 결과다. 현재 수치는 [v2 검증 보고서](strategy/graph-agentic-rag-v2-validation.md)를 참고한다.

| 검사 | 확인한 결과 | 해석 |
|---|---|---|
| [논문 키 대조](../artifacts/graph-agentic-rag-2027-01/identity.json) | 고유 키 1,312개 중 원래 키가 그대로 일치한 것은 2개였다. 보정 후 전체 청크와 충분한 초록이 일치한 1,220개를 연결하고 제목 후보 71개, 충돌 17개, 모호 4개를 보류했다. | 제목 후보가 유일하고 128자 이상 초록과 저장한 모든 청크가 일치해야 구형 키를 콘텐츠로 연결한다. 원문 판본을 독립적으로 확인했다는 뜻은 아니다. |
| [KCI 구조 검사](../artifacts/graph-agentic-rag-2027-01/kci-structural.json) | 1,000개 사례에 고정·적응형과 DOI 전용·제목 허용을 교차한 4,000회에서 SQL 대조 위반 0건. DOI 전용에서 2홉 실행 772→531회, 확인 후보 3,093→2,570개. | 같은 표본과 매칭 방식에서 반환 목록이 일치했다. 두 번째 단계 실행은 31.2% 줄었다. 실제 지연이나 정확도 개선율로 해석할 수 없다. |
| 공개 비교 | HippoRAG·GFM-RAG 두 리뷰의 방향별 64개 조합에서 원래 비교는 모두 보류했다. 24개는 같은 표에서 조건부 비교가 가능했고 40개는 계속 보류했다. | 두 리뷰에서 파생된 회귀 사례다. 새로운 논문에서의 성공률은 미확인이다. |
| [정책 재생](../artifacts/graph-agentic-rag-2027-01/policy-replay.json) | 합성 9문항에서 고정 텍스트 3개, 고정 그래프 5개, 적응형 텍스트 4개, 적응형 그래프 6개가 정답 또는 올바른 보류였다. 적응형 그래프는 고정 그래프 대비 2승 1패 6무였다. | 검색기와 모델 응답은 모의 입력이다. 모든 군에서 부정문 1건을 잘못 채택했고 공급자 장애 1건을 실패로 남겼다. 인용문 일치만으로 의미가 보장되지 않는다. |

**KCI 검색 시간.** 같은 1,000개 사례에서 한 프로세스가 순차 실행하고 여섯 문항 단위로 실행 순서를 바꿨다. 시작 논문을 후속·선행 방향별 500개씩 등간격으로 추출하고 절반에 시작 논문 제목에서 얻은 키워드를 넣었다. DOI 전용의 로컬 조회 p95는 고정 1.3965ms, 적응형 1.1502ms였다. 제목 매칭을 포함한 p95는 각각 2.1121ms와 1.5733ms였다. SQLite 연결부터 결과 구성까지만 측정했다. 캐시 상태, 기기와 부하의 영향을 받으며 HTTP·모델·독립 SQL 검증 시간은 제외했다.

**최신 화면 검증**에서 웹 테스트 1,273건, 관련 서버 테스트 272건과 그래프 브라우저 테스트 19건이 통과했다. [웹 빌드와 렌더러 크기](strategy/graph-research-polish.md)도 확인했다.

**v2 검증 당시** MCP 단위 테스트 521건, 빌드한 wheel을 사용하는 로컬 통합 테스트 2건, 웹 103개 파일의 테스트 1,223건과 웹 프로덕션 빌드가 통과했다. 검색 관련 서버 테스트는 619건 통과와 예상 밖 통과 5건이었다. MCP의 Ruff·mypy, 서버 Ruff 및 신규 서버 모듈·평가 스크립트 6개에 대한 mypy, 서버 소스에서 추출한 API 계약도 확인했다.

서버 전체 회귀 실행에서는 같은 프로세스 안에서 FAISS의 OpenMP가 중단돼 FAISS 12건을 분리했고 모두 통과했다. 나머지 오프라인 실행에서 3,910건 통과, 73건 건너뜀, 예상된 실패 1건, 예상 밖 통과 5건이었다. DNS가 필요한 기존 PDF 리디렉션 테스트 1건은 오프라인에서 실패해 HTTP 응답을 모의 처리하고 DNS를 허용한 별도 실행에서 통과했다. 이 집계 이후 추가한 회귀 사례는 검색 관련 검사에 포함했다. 서로 겹치는 테스트 수를 합산하지 않는다. 당시 웹 빌드의 대형 청크 경고는 최신 빌드에서 해소됐다. Plotly를 사용하는 화면은 여전히 별도 파일 약 1.11MB를 불러온다.

웹과 MCP에서 공개 검색을 선택하면 외부 공급자 사용료가 발생할 수 있다. 이번 실험은 실제 유료 모델과 개인 자료를 사용하지 않았다. 독립 한국어 평가셋, 실제 모델의 의미 판단, 운영 요청 분포와 p95, 실제 비용에 대한 채택 기준은 미검증이다. 기본 검색은 유지한다.

## 재실행

서버 저장소 루트에서 로컬 공개 자료의 경로를 지정한다.

```sh
python -B -m scripts.audit_graph_identity --graph data/graph/paper_graph.pkl --chunks data/light_rag/chunk_kv.json
python -B scripts/evaluate_kci_exploration.py --db data/kci.db --samples 1000 --dense-samples 1000 --timing
python -B -m scripts.audit_abstract_coverage --db data/kci.db --samples 2000
python -B -m scripts.evaluate_evidence_windows
python -B -m scripts.evaluate_graph_policy
python -B -m scripts.evaluate_graph_policy --example
PAPERREVIEW_OFFLINE_TESTS=1 python -m pytest -q tests/test_graph_agentic_search.py tests/test_graph_identity.py tests/test_graph_policy_eval.py tests/test_kci_exploration.py tests/test_react_search_lifecycle.py tests/test_graph_search_deadline.py tests/test_evidence_windows_eval.py tests/test_abstract_coverage.py
(cd web-ui && npm test -- --maxWorkers=4 && npm run build)
```

MCP 저장소 루트에서는 서버 작업 트리와 해당 Python 가상환경을 지정한다. 통합 테스트는 임시 사용자와 데이터를 만들고 로컬 Uvicorn·MCP 표준 입출력을 연결한다. 외부 학술 검색과 모델만 모의 처리한다.

```sh
.venv/bin/python scripts/check_upstream_source_contract.py "$JH_TEST_BACKEND"
.venv/bin/pytest -q tests/unit
JH_TEST_BACKEND="$JH_TEST_BACKEND" JH_BACKEND_PYTHON="$JH_BACKEND_PYTHON" .venv/bin/pytest -q tests/integration/test_graph_runtime.py tests/integration/test_decision_runtime.py
```
