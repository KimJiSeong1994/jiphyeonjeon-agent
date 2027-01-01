---
name: jh-setup
description: 집현전 MCP를 Codex 또는 Claude Code에 설치하거나 만료된 로그인을 갱신한다. "집현전 연결", "집현전 agent 설치", "jiphyeonjeon setup"에 사용한다.
---

# /jh:setup

1. 사용자가 지정한 클라이언트를 선택한다. 지정하지 않으면 현재 클라이언트를 사용한다. 두 곳 모두 요청한 경우에만 `--client both`를 쓴다. 기존 클라이언트의 토큰을 다른 클라이언트로 복사하지 않는다.
2. 설치할 저장소에 `scripts/setup.sh`와 `pyproject.toml`이 있고 프로젝트 이름이 `jiphyeonjeon-mcp`인지 확인한다. `uv`와 선택한 클라이언트 CLI가 필요하다.
3. 기기에 포함된 공개 리뷰 검색·비교는 로그인 없이 사용할 수 있다. 온라인 논문 검색과 상세 조회는 계정이 필요하다. 오프라인 모드로 전환하면 같은 이름의 기존 계정 연결을 대체하므로 현재 등록을 먼저 확인한다. 비밀번호와 토큰은 대화, 로그, 명령 문자열에 넣지 않는다.
4. 아래에서 해당하는 명령 하나를 저장소 루트에서 실행한다. 계정 모드에서는 사용자가 본인 터미널의 비공개 입력란에 로그인한다. 터미널에 이미 설정한 `JIPHYEONJEON_TOKEN`도 사용할 수 있다.

```bash
bash scripts/setup.sh --client codex --offline
bash scripts/setup.sh --client codex
bash scripts/setup.sh --client claude
bash scripts/setup.sh --client both
```

5. Codex에서는 `codex mcp get jiphyeonjeon`, Claude Code에서는 `claude mcp get jiphyeonjeon`으로 확인한다. 이전 버전의 출력에 인증 정보가 있을 수 있으므로 원문을 대화에 붙이지 않는다. 새 세션에서 `/mcp`로 연결을 확인하고 `search_review_knowledge`로 `gfm-rag`를 조회한다.
6. 등록한 클라이언트, 오프라인·계정 모드, 검증 결과를 보고한다. 스킬 위치는 Codex의 경우 `~/.agents/skills`, Claude Code의 경우 `~/.claude/skills`다. 인증이 만료되면 해당 클라이언트의 계정 설치 명령만 다시 실행한다.
