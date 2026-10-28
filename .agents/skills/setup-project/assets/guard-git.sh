#!/usr/bin/env bash
# Claude Code PreToolUse hook (matcher: Bash). Denies history-destroying git
# commands outright and asks the human before any push. Reads the hook JSON on
# stdin; needs no jq.

input="$(cat)"
if command -v python3 >/dev/null 2>&1; then
  cmd="$(printf '%s' "$input" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("command",""))' 2>/dev/null)" || cmd="$input"
else
  cmd="$input"
fi

decide() { # <allow|deny|ask> <reason>
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"%s","permissionDecisionReason":"%s"}}\n' "$1" "$2"
  exit 0
}

# git, then optional -C <dir> / -c <key=val>, then the subcommand.
G='(^|[;&|(]|[[:space:]])git([[:space:]]+-[Cc][[:space:]]+[^[:space:]]+)*[[:space:]]+'

DENY=(
  "${G}push([[:space:]].*)?[[:space:]](--force|--force-with-lease|-f|--mirror|--delete|-d|:[^[:space:]]+|\+[^[:space:]]+)([[:space:]=]|$)"
  "${G}reset([[:space:]].*)?[[:space:]]--hard"
  "${G}clean([[:space:]].*)?[[:space:]]-[a-zA-Z]*f"
  "${G}branch([[:space:]].*)?[[:space:]]-D"
  "${G}(checkout|restore)[[:space:]]+(--[[:space:]]+)?\\.([[:space:]]|$)"
  "${G}stash[[:space:]]+(drop|clear)"
  "${G}filter-(branch|repo)"
)
ASK=(
  "${G}push([[:space:]]|$)"
)

for p in "${DENY[@]}"; do
  if printf '%s' "$cmd" | grep -qE "$p"; then
    decide deny "Blocked by the project's git guard: this command can destroy work or history. Ask the user to run it themselves if it is really needed."
  fi
done
for p in "${ASK[@]}"; do
  if printf '%s' "$cmd" | grep -qE "$p"; then
    decide ask "git push publishes work: confirm before it runs."
  fi
done
exit 0
