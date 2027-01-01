#!/usr/bin/env bash
# Keep a single set of skill sources. Adapt skill mentions to the chosen client.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
case "${1:-claude}" in
  claude) clients=(claude) ;;
  codex)  clients=(codex) ;;
  both)   clients=(claude codex) ;;
  *) echo 'Expected claude, codex or both.' >&2; exit 2 ;;
esac

for client in "${clients[@]}"; do
  if [ "$client" = codex ]; then
    dest="$HOME/.agents/skills"
  else
    dest="$HOME/.claude/skills"
  fi
  for file in "$root"/skills/jh-*.md; do
    name="$(basename "$file" .md)"
    mkdir -p "$dest/$name"
    if [ "$client" = codex ]; then
      sed 's|/jh:|$jh-|g' "$file" > "$dest/$name/SKILL.md"
    else
      cp "$file" "$dest/$name/SKILL.md"
    fi
  done
  echo "Installed 집현전 skills in $dest"
done
