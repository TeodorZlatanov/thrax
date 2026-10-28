#!/bin/sh
# Forward each "local_port:host:port" in FORWARD_PORTS to the compose network, then run the MCP
# server. The browser then reaches that service on its own localhost.
set -eu

for forward in ${FORWARD_PORTS:-}; do
  local_port="${forward%%:*}"
  target="${forward#*:}"
  echo "[mcp-playwright] forwarding localhost:${local_port} -> ${target}"
  socat "TCP-LISTEN:${local_port},bind=127.0.0.1,fork,reuseaddr" "TCP:${target}" &
done

exec playwright-mcp "$@"
