---
name: jh-update
description: 집현전 MCP와 현재 클라이언트의 스킬을 업데이트한다. "집현전 업데이트", "jh update", "update jiphyeonjeon-agent"에 사용한다.
---

# /jh:update

1. 사용자가 지정한 설치 위치 또는 등록된 `jiphyeonjeon` MCP의 실행 파일 위치로 저장소를 확인한다. 설정 전체와 인증값을 출력하지 않는다. `pyproject.toml`의 프로젝트 이름이 `jiphyeonjeon-mcp`인지 확인한다.
2. 해당 저장소에서 `git status --short --branch`를 확인한다. 미커밋 작업이 있으면 자동으로 삭제하거나 강제 업데이트하지 않는다. 다른 프로젝트나 사용자의 기능 브랜치에 배포 브랜치를 병합하지 않는다.
3. Codex는 `--client codex`, Claude Code는 `--client claude`를 쓴다. 두 클라이언트의 스킬을 모두 갱신하도록 요청받은 경우에만 `--client both`를 쓴다.

```bash
bash scripts/update.sh --client codex --dry-run
bash scripts/update.sh --client codex
```

4. 업데이트는 origin/main의 빠른 병합, 잠금 파일에 따른 환경 동기화, 선택한 스킬 재설치 순으로 진행된다. 기존 연결의 인증 모드는 유지된다. 병합이 거절되면 커밋을 보존하고 차이를 보고한다.
5. 전후 버전과 커밋, 스킬 갱신 여부를 보고하고 새 세션에서 `/mcp` 연결 확인을 안내한다. 계정 토큰이 만료된 경우에만 별도로 `/jh:setup`을 사용한다.
