#!/usr/bin/env bash
# Register the checkout as a stdio server for Claude Code, Codex, or both.
set -euo pipefail

for candidate in "$HOME/.local/bin" "$HOME/.cargo/bin" "/opt/homebrew/bin" "/usr/local/bin"; do
  case ":$PATH:" in
    *":$candidate:"*) ;;
    *) [ -d "$candidate" ] && PATH="$candidate:$PATH" ;;
  esac
done
export PATH
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if ! command -v uv >/dev/null; then
  echo "Install uv first (https://docs.astral.sh/uv/)." >&2
  exit 2
fi

# Keep the interpreter tied to this checkout, even from another project's venv.
export UV_PROJECT_ENVIRONMENT="$REPO_ROOT/.venv"
( unset JIPHYEONJEON_TOKEN; cd "$REPO_ROOT" && uv sync --frozen )
exec "$REPO_ROOT/.venv/bin/python" -I "$REPO_ROOT/scripts/setup_client.py" "$@"
