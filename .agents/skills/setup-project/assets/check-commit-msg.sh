#!/usr/bin/env bash
# git commit-msg hook: reject a commit message that doesn't follow docs/agents/git-conventions.md.
#   <type>(<scope>)!: <summary>   first line at most 72 characters, no emojis
#   no AI attribution: no Co-Authored-By trailer naming an agent, no "Generated with" line
# Merge, revert, fixup, and squash messages that git writes itself pass through (attribution is
# checked on them too).
set -euo pipefail

msg_file="${1:?usage: check-commit-msg.sh <commit message file>}"
first="$(grep -v '^#' "$msg_file" | sed -n '1p')"

body="$(grep -v '^#' "$msg_file")"
if printf '%s\n' "$body" | grep -qiE '^co-authored-by:.*(claude|anthropic|openai|codex|copilot|chatgpt|gpt|gemini|cursor|devin|aider)'; then
  echo "commit message rejected: no AI co-author trailer (see docs/agents/git-conventions.md)" >&2; exit 1
fi
if printf '%s\n' "$body" | grep -qiE 'generated (with|by) .*(claude|codex|copilot|chatgpt|gpt|gemini|cursor|ai\b)'; then
  echo "commit message rejected: no \"Generated with\" attribution (see docs/agents/git-conventions.md)" >&2; exit 1
fi

case "$first" in
  "Merge "*|"Revert \""*|"fixup! "*|"squash! "*|"amend! "*) exit 0 ;;
esac

types='feat|fix|refactor|perf|test|docs|chore|ci|build|style|revert'
fail() {
  {
    echo "commit message rejected: $1"
    echo "  got:      $first"
    echo "  expected: <type>(<scope>): <summary>, e.g. feat(auth): add password reset"
    echo "  types:    ${types//|/, }"
    echo "  see docs/agents/git-conventions.md"
  } >&2
  exit 1
}

printf '%s' "$first" | grep -qE "^($types)(\([a-z0-9][a-z0-9/._-]*\))?!?: [^ ]" \
  || fail "the first line must be <type>(<scope>): <summary>"
[ "${#first}" -le 72 ] || fail "the first line is ${#first} characters; keep it to 72"
printf '%s' "$first" | grep -qE '\.$' && fail "no period at the end of the first line"
if grep -v '^#' "$msg_file" | grep -qP '[\x{1F300}-\x{1FAFF}\x{2600}-\x{27BF}]' 2>/dev/null; then
  fail "no emojis"
fi
exit 0
