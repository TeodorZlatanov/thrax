#!/usr/bin/env bash
# Claude Code PostToolUse hook: format each file the agent writes or edits, right after the edit,
# with the project's own formatter. Formatting never blocks the agent: a file that doesn't parse
# yet (mid-refactor) is left alone, and the commit's check catches what is still wrong.
#
# /setup-project fills in the formatter for each file type from docs/agents/commands.md.
set -uo pipefail

file="$(python3 -c 'import json, sys; print(json.load(sys.stdin).get("tool_input", {}).get("file_path", ""))' 2>/dev/null)"
[ -n "$file" ] && [ -f "$file" ] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0

# The formatters live in the toolbox container; when it isn't running, the commit check formats.
rel="${file#"$PWD"/}"
in_toolbox() { docker compose --profile dev exec -T toolbox "$@"; }

case "$rel" in
  .agents/*|reference/*) ;;
  *.py) in_toolbox sh -c 'ruff format --quiet "$1" && ruff check --fix --quiet "$1"' _ "$rel" ;;
  src/web/*.ts|src/web/*.tsx|src/web/*.css|src/web/*.json)
    in_toolbox sh -c 'cd src/web && pnpm exec oxfmt "${1#src/web/}"' _ "$rel" ;;
  *) ;;
esac >/dev/null 2>&1

exit 0
