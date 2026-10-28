#!/usr/bin/env bash
# Local development in Docker: the one entry point for the app and its tools.
#
#   ./dev.sh up [service...]     install from the lockfiles, then start the app
#   ./dev.sh down                stop it
#   ./dev.sh logs [service...]   follow the logs
#   ./dev.sh sh                  a shell in the toolbox
#   ./dev.sh run <command...>    run a command in the toolbox, e.g. ./dev.sh run pnpm test
#   ./dev.sh pnpm|npm|npx|node|uv|uvx|python <args...>
#                                shorthand for run, e.g. ./dev.sh pnpm add zod
#
# Every package install happens in a container, under the project's five-day minimum package age.
set -euo pipefail

cd "$(dirname "$0")"
export HOST_UID="${HOST_UID:-$(id -u)}" HOST_GID="${HOST_GID:-$(id -g)}"
compose=(docker compose --profile dev)

cmd="${1:-help}"
[ $# -gt 0 ] && shift
case "$cmd" in
  up)   "${compose[@]}" up -d --build "$@" && "${compose[@]}" ps ;;
  down) "${compose[@]}" down ;;
  logs) "${compose[@]}" logs -f --tail 100 "$@" ;;
  sh)   "${compose[@]}" run --rm --no-deps deps bash ;;
  run)  "${compose[@]}" run --rm --no-deps deps "$@" ;;
  pnpm|npm|npx|node|uv|uvx|python|python3) "${compose[@]}" run --rm --no-deps deps "$cmd" "$@" ;;
  *)    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; [ "$cmd" = help ] || exit 2 ;;
esac
