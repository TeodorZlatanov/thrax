#!/usr/bin/env bash
# Start, stop, and reset the two Playwright MCP browsers.
#
#   .docker/browsers/browsers.sh up        build if needed, start both, wait until they answer
#   .docker/browsers/browsers.sh status    whether each browser answers
#   .docker/browsers/browsers.sh down      stop both; logins are kept
#   .docker/browsers/browsers.sh reset     remove both and their profiles; logins are gone
#   .docker/browsers/browsers.sh hook      for a session-start hook: start them if the image is
#                                          built and Docker is running, print one status line,
#                                          never fail
set -euo pipefail

cd "$(dirname "$0")/../.."
services=(mcp-playwright mcp-playwright-b)
compose=(docker compose --profile browsers)

# The published ports come from compose.yaml, where /setup-project chose a pair no other project uses.
mapfile -t ports < <("${compose[@]}" config --format json 2>/dev/null | python3 -c '
import json, sys
services = json.load(sys.stdin)["services"]
for name in ("mcp-playwright", "mcp-playwright-b"):
    print(services[name]["ports"][0]["published"])
')
[ "${#ports[@]}" -eq 2 ] || { echo "Browsers: cannot read their ports from the compose setup (is .docker/browsers/compose.yaml included?)"; exit 0; }

# Any HTTP response counts, including the 403 the DNS-rebind guard gives a 127.0.0.1 Host header:
# the server is listening. (Agents must connect through localhost.)
answers() {
  local code
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "http://127.0.0.1:$1/mcp" || true)"
  [ -n "$code" ] && [ "$code" != "000" ]
}

project() { docker compose config 2>/dev/null | sed -n 's/^name: //p' | head -1; }

built() { # both images exist, so starting them won't trigger a multi-minute build
  local p; p="$(project)"
  docker image inspect "$p-${services[0]}" "$p-${services[1]}" >/dev/null 2>&1
}

wait_up() {
  local i port
  for port in "${ports[@]}"; do
    for i in $(seq 1 30); do answers "$port" && break; sleep 1; done
    answers "$port" || { echo "browser on port $port did not answer; logs: docker compose logs ${services[0]}" >&2; return 1; }
  done
}

status_line() {
  local out="" i
  for i in 0 1; do
    if answers "${ports[$i]}"; then out+="${services[$i]} up (:${ports[$i]}), "; else out+="${services[$i]} down, "; fi
  done
  echo "Browsers: ${out%, }."
}

case "${1:-status}" in
  up)
    "${compose[@]}" up -d --build "${services[@]}"
    wait_up
    status_line
    echo "If the agent was already running, reconnect its MCP servers (/mcp in Claude Code) or restart it."
    ;;
  status)
    status_line
    ;;
  down)
    "${compose[@]}" stop "${services[@]}"
    ;;
  reset)
    "${compose[@]}" rm --stop --force "${services[@]}"
    p="$(project)"
    for v in pw-profile-a pw-profile-b; do
      docker volume rm "${p}_${v}" >/dev/null 2>&1 && echo "Removed the browser profile ${p}_${v}."
    done
    echo "Both browsers are gone, and so are their logins. Start again with: $0 up"
    ;;
  hook)
    if ! docker info >/dev/null 2>&1; then
      echo "Browsers: Docker is not running, so browser testing is unavailable."
      exit 0
    fi
    if ! answers "${ports[0]}" || ! answers "${ports[1]}"; then
      if ! built; then
        echo "Browsers: not built yet. Ask the user to run .docker/browsers/browsers.sh up."
        exit 0
      fi
      "${compose[@]}" up -d "${services[@]}" >/dev/null 2>&1 || true
      wait_up >/dev/null 2>&1 || true
    fi
    status_line
    ;;
  *)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
