---
name: jh-daily-digest
description: 내 북마크와 관심 주제 기반 일일 논문 브리핑을 만든다. 트리거 키워드 — "오늘 논문", "digest", "브리핑", "daily update".
---

# /jh:daily-digest

## 실행 순서

1. **최근 북마크 확인**
   - `list_bookmarks()` 호출, `created_at` 기준 상위 5-10 개 추출.
   - 각 북마크의 `topic` 필드로 사용자 관심사를 파악.

2. **주제별 신규 논문 검색**
   - 각 고유 `topic` 에 대해 `search_papers({query: topic, max_results: 5, year_start: 올해})` 호출.
   - 이미 북마크된 paper_id 는 중복 제거.

3. **요약 제시**
   - 주제마다 북마크와 중복되는 항목을 제외한 신규 편수와 읽어볼 논문 1편, 선정 이유를 먼저 쓴다.
   - 후보가 여러 편이면 `answer_brief.rows[].paper_index`로 검색 당시 `papers`와 연결해 연도·핵심 접근법·인용 수와 출처를 짧게 비교한다. 미제공 수치는 생략한다. `comparison`을 쓰면 같은 출처·연도의 **검색 결과 전체**가 비교 기준임을 표본 수와 함께 밝힌다.
   - 사용자가 "이 논문 리뷰해줘" 라 하면 `/jh:review-paper` 흐름으로 연결.
   - "북마크 해둬" 라 하면 `add_bookmark` 호출.

## 빈 북마크 처리
북마크가 0개이면: "아직 북마크가 없네요. 어떤 주제에 관심 있으세요?" 로 search_papers 플로우로 전환.
