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

case "$file" in
  # One line per file type, using the repo's formatter on a single file. Examples:
  # *.ts|*.tsx|*.js|*.jsx|*.css|*.json|*.md) pnpm exec prettier --write --log-level=warn "$file" ;;
  # *.py) uv run ruff format --quiet "$file" && uv run ruff check --fix --quiet "$file" ;;
  # *.go) gofmt -w "$file" ;;
  # *.rs) rustfmt --edition 2021 "$file" ;;
  *) ;;
esac >/dev/null 2>&1

exit 0
