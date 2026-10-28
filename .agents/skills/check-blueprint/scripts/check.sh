#!/usr/bin/env bash
set -uo pipefail

# Mechanical six-box check on a blueprint directory.
#
#   check.sh [<blueprint-dir>]     (default: docs/blueprint)
#
# A box is ticked when its document exists, says `Status: signed off`, carries
# `Signed off by: <name>, <YYYY-MM-DD>`, and has no unticked `- [ ]` item under
# `## Open questions`. Prints one line per box, warnings, then the verdict.
# Exits 0 only when all six boxes are ticked.

DIR="${1:-docs/blueprint}"

FILES=(prd.md tech.md app-flow.md design-brief.md data-and-access.md plan.md)
BOXES=(
  "A feature list I've read and agreed to"
  "The tools it runs on, written down and fixed"
  "A map of every page and what each click does"
  "A design brief that matches our brand"
  "A plan for where client data lives and who sees it"
  "A build order with points where I sign off"
)

ticked=0
data_ticked=0
warnings=()

for i in "${!FILES[@]}"; do
  n=$((i + 1))
  f="$DIR/${FILES[$i]}"
  reason=""

  if [ ! -f "$f" ]; then
    reason="missing ($f)"
  else
    status="$(grep -m1 -i '^Status:' "$f" | sed 's/^[Ss]tatus:[[:space:]]*//' | tr '[:upper:]' '[:lower:]' | sed 's/[[:space:]]*$//')"
    signoff="$(grep -m1 -i '^Signed off by:' "$f" | sed 's/^[Ss]igned off by:[[:space:]]*//')"
    signdate="$(printf '%s' "$signoff" | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}' | tail -1)"
    open="$(awk '
      /^## / { inopen = ($0 ~ /^## Open questions/) ; next }
      inopen && /^[[:space:]]*- \[ \]/ { c++ }
      END { print c + 0 }
    ' "$f")"
    placeholders="$(awk '
      /^```/ { fence = !fence; next }
      !fence && /<[A-Za-z#YD][^>]*>/ { c++ }
      END { print c + 0 }
    ' "$f")"

    if [ "$status" != "signed off" ]; then
      reason="not signed off (Status: ${status:-none})"
    elif [ -z "$signdate" ]; then
      # Local change: this project signs off with a date only, no name (docs/agents/blueprint.md).
      reason="sign-off line needs a date (Signed off by: <YYYY-MM-DD>)"
    elif [ "$open" -gt 0 ]; then
      reason="$open open question(s)"
    fi

    if [ "$placeholders" -gt 0 ]; then
      warnings+=("${FILES[$i]}: $placeholders line(s) still look like template placeholders (<...>)")
    fi
    if [ -n "$signdate" ] && git -C "$(dirname "$f")" rev-parse --git-dir >/dev/null 2>&1; then
      last="$(git -C "$(dirname "$f")" log -1 --format=%cs -- "$(basename "$f")" 2>/dev/null)"
      if [ -n "$last" ] && [[ "$last" > "$signdate" ]]; then
        warnings+=("${FILES[$i]}: changed in a commit on $last, after its sign-off on $signdate; confirm the sign-off still holds")
      fi
    fi
  fi

  if [ -z "$reason" ]; then
    ticked=$((ticked + 1))
    [ "$n" -eq 5 ] && data_ticked=1
    printf '[x] %d. %s\n' "$n" "${BOXES[$i]}"
  else
    printf '[ ] %d. %s: %s\n' "$n" "${BOXES[$i]}" "$reason"
  fi
done

for w in "${warnings[@]+"${warnings[@]}"}"; do
  printf 'warning: %s\n' "$w"
done

echo
if [ "$ticked" -eq 6 ]; then
  echo "6/6: there's a plan. Building can start."
  exit 0
elif [ "$ticked" -ge 3 ]; then
  echo "$ticked/6: get the missing ones written and signed off first. It takes far less time than fixing the build later."
elif [ "$ticked" -ge 0 ]; then
  echo "$ticked/6: nobody has decided what's being built yet. Stop before anything gets made."
fi
if [ "$data_ticked" -eq 0 ]; then
  echo "Box 5 (data and access) is unticked: never start building without it."
fi
exit 1
