# 집현전 심층 탐색 화면 디자인 검토

2027년 1월 1일 · Graph Agentic RAG v2 · 로컬 Chromium 검증

후속 작업에서 질문 수정 후 읽기 위치를 복원하고 그래프 오류 복구와 로딩을 개선했다. 최신 측정과 적용 방법는 [후속 검증 보고서](graph-research-polish.md)와 [적용 안내](../graph-agentic-rag.md)에 정리했다.

[기존 화면과 개선 화면을 직접 전환하기](../../artifacts/graph-agentic-rag-2027-01/design/compare.html) · [질문 작성](../../artifacts/graph-agentic-rag-2027-01/design/1300-light-input.png) · [논문 검토](../../artifacts/graph-agentic-rag-2027-01/design/1300-light-review.png) · [모바일 문맥](../../artifacts/graph-agentic-rag-2027-01/design/360-light-context.png) · [어두운 테마](../../artifacts/graph-agentic-rag-2027-01/design/390-dark-review.png)

**검색한 질문과 근거를 한 화면에서 대조하는 것**을 기준으로 삼았다. 서버의 `DESIGN.md` 중 Research workspace, Paper relationships, Accessibility, Reviewing and sharing evidence를 적용하고 Public graph research 항목을 추가했다. 공개 질문 전송 범위, 그래프 탐색 알고리즘, 답변 보류 기준은 유지했다.

## 1. 실제로 어디에서 읽기가 끊겼나

| 관찰 | 적용한 변경 | 확인 방법 |
|---|---|---|
| 검색 뒤에도 질문 입력란과 전송 안내가 상단에 남아 작은 화면에서 인용문을 보려면 스크롤이 필요했다. | 작성 화면과 결과 화면을 구분했다. 데스크톱은 왼쪽에 질문과 단계별 탐색 이력, 오른쪽에 판정과 근거를 둔다. 모바일은 탐색 과정을 접고 긴 질문을 펼쳐 볼 수 있다. | [변경 전](../../artifacts/graph-agentic-rag-2027-01/design/qa-before.json)과 [변경 후](../../artifacts/graph-agentic-rag-2027-01/design/qa-final.json)의 첫 인용 위치를 비교했다. |
| 주의가 필요한 문장과 일반 후보가 비슷하게 보였다. | 보류에는 일시정지 기호와 황갈색, 발췌에는 책 기호와 청록색을 사용했다. 모든 상태에 글자로 의미를 적었다. ‘주의 문장만’을 켜면 원래의 번호와 전체 편수가 유지된다. | [보류와 필터](../../artifacts/graph-agentic-rag-2027-01/design/1300-light-filtered.png), [초록 근거가 있는 경우](../../artifacts/graph-agentic-rag-2027-01/design/1300-light-answer.png), [결과 없음](../../artifacts/graph-agentic-rag-2027-01/design/1300-light-empty.png)을 대조했다. |
| 문맥을 열면 인용문이 두 번 반복되고 탐색 경로의 시작과 끝을 구분하기 어려웠다. | 접은 인용문을 원문 안의 강조 구간으로 대체했다. 앞뒤 최대 180자, 유니코드 기준 글자 위치와 연결된 논문의 제목을 함께 표시한다. | [데스크톱 문맥](../../artifacts/graph-agentic-rag-2027-01/design/1300-light-context.png)과 [모바일 다크 모드](../../artifacts/graph-agentic-rag-2027-01/design/390-dark-context.png)에서 같은 문장과 경로를 확인했다. 문맥 전환에는 추가 통신이 없다. |
| 같은 창에서 초안을 고치면 기존 검색 결과를 잃었다. | ‘질문 수정’으로 초안을 열고 ‘결과로 돌아가기’로 전송했던 질문과 결과를 다시 읽는다. 다시 편집할 때 초안이 남는다. 재검색이 실패해도 직전 성공 결과로 돌아갈 수 있다. | 초안과 실제 전송 질문을 서로 다르게 입력하고, 명시적으로 다시 보낼 때만 요청되는지 검사했다. 닫으면 임시 상태를 지운다. |
| 긴 결과에서 닫기가 사라지고 키보드로 복귀하기 어려웠다. | 공용 `useModalDialog`로 열고 닫는다. 머리글을 스크롤 영역 밖에 두고, 작성·취소·결과·편집 단계에 맞춰 포커스를 이동한다. | 키보드로 열기, Tab·Shift+Tab, Escape와 닫기, 호출 버튼으로의 복귀, 요청 취소와 지연 응답을 확인했다. |
| 논문 상세에서 피인용 수를 제공하지 않은 경우 큰 숫자 0이 보였다. 직접·간접 인용의 논문 ID도 항상 펼쳐져 있었다. | 제공된 피인용 수만 저자·연도 옆에 적는다. 실제로 제공된 0은 표시한다. 직접·간접 목록을 나누고 식별자와 인용 방향은 ‘인용 경로’에서 확인한다. | [KCI 밝은 테마](../../artifacts/graph-agentic-rag-2027-01/design/kci-light-panel.png)와 [어두운 테마](../../artifacts/graph-agentic-rag-2027-01/design/kci-dark-panel.png), 값 누락·0·1,002회 표시, 선행·후속 전환을 검증했다. |

## 2. 얼마나 달라졌나

동일한 모의 검색 결과 6편에 긴 영문 제목을 포함했다. 첫 인용문의 윗변을 브라우저 화면 상단에서 측정했다. 비교 페이지는 설명용으로 2편을 보여 주므로 아래 수치의 측정 화면과 구성이 다르다.

| 화면 | 첫 인용 시작 위치 | 목록 끝까지 스크롤한 뒤 닫기 버튼의 위치 |
|---|---|---|
| 320 × 568 | 699px → 498px, 201px 위로 이동 | 화면 밖 −2,247px → 화면 안 8px |
| 1440 × 900 | 619px → 422px, 197px 위로 이동 | 화면 밖 −1,166px → 화면 안 106px |

작은 화면에서도 첫 근거의 시작이 보였다. 문장 전체가 한 화면에 들어간다는 의미는 아니다. 이 검사는 레이아웃과 조작에 관한 것이며 독자의 이해도, 탐색 속도, 실제 검색 정확도를 측정하지 않았다.

## 3. 검증과 적용

- 320 × 568, 390 × 844, 844 × 390, 1440 × 900에서 라이트·다크 모드와 일반·긴 질문을 조합했다. [일반 질문 8개](../../artifacts/graph-agentic-rag-2027-01/design/qa-final.json)와 [긴 질문 8개](../../artifacts/graph-agentic-rag-2027-01/design/qa-long.json)가 통과했다. 작은 화면의 버튼과 펼침 조작은 높이 44px 이상이었다. 가로 넘침, 페이지 오류, 외부 요청은 발견되지 않았다.
- 웹 103개 테스트 파일에서 1,243건이 통과했다. TypeScript 검사와 프로덕션 빌드가 통과했다. 변경 파일의 ESLint 오류는 없고 기존 SearchPage 경고 5개 및 대형 번들 경고가 남았다.
- 검증은 모의 API를 사용한 로컬 Chromium에서 실행했다. 실제 모바일 키보드, 다른 브라우저, 화면 읽기 도구를 사용한 검사는 남아 있다. 운영에 배포하지 않았다.

최신 웹·서버 코드는 [PaperReview #502](https://github.com/KimJiSeong1994/PaperReview/pull/502)에 포함된다. [기능 활성화와 동작 조건](../graph-agentic-rag.md)을 참고한다.
