# Setting up the browsers

`/setup-project` follows this when the user wants browser testing. Two Playwright MCP servers run in Docker, each driving its own headless Chromium, and the coding agent uses them through MCP tools. Propose the whole change as one list, install what the user accepts, then prove it.

## 0. Preconditions

- **A UI that runs locally.** In a new project, `/setup-project` has just created the app skeleton (its section F); start it once to find its URL.
- **Docker is running:** `docker info`. If not, say so and stop; nothing here works without it.
- **Ask the user**, recommendation first:
  - Set up the two browsers? (Recommend yes for anything with screens.)
  - Start them automatically when an agent session starts? (Recommend yes. Starting takes a few seconds once the image is built.)

## 1. The containers

Copy these from this skill's `setup/` folder into `.docker/browsers/`, keeping `browsers.sh` and the entrypoint executable: `mcp-playwright.Dockerfile`, `mcp-playwright-entrypoint.sh`, `compose.yaml`, `browsers.sh`.

**Pick the ports.** Each project needs its own pair, because another project's browsers may be running (they restart with Docker). Use 8931 and 8932 unless `docker ps --format '{{.Ports}}'` or `ss -ltn` shows either taken; otherwise the next free pair (8933 and 8934, and so on). In `compose.yaml`, each service's `--port` and both sides of its `ports:` mapping must be that service's number. Use the same pair in the MCP config below.

Wire `compose.yaml` into the project's compose setup:

- A root compose file exists (`compose.yaml`, `docker-compose.yml`, ...): add `.docker/browsers/compose.yaml` to its top-level `include:` list (Docker Compose 2.20 or later; check `docker compose version`).
- None exists: create `compose.yaml` at the root holding only that `include:`.

The services carry the `browsers` profile, so a plain `docker compose up` of the app does not start them. If the project starts its dev stack with a named profile and the user wants the browsers to come up with it, add that profile to the `profiles:` list in `.docker/browsers/compose.yaml`.

## 2. How the browsers reach the app

The browsers run inside Docker: their `localhost` is the container, not the machine. Agree the URL with the user and record it in the docs file (step 5):

| The app runs | The browsers open | Also needed |
|---|---|---|
| In the same compose project | `http://<service>:<port>` | If the app's services use a named network, add the same `networks:` to both browser services. |
| On the host (e.g. `pnpm dev`) | `http://host.docker.internal:<port>` | The dev server must accept that host (Vite: `server.allowedHosts`), and listen on all interfaces (`--host`). |
| Anywhere, but its login only accepts a `localhost` origin (OAuth providers usually do) | `http://localhost:<port>` | Set `FORWARD_PORTS: "<port>:<service or host.docker.internal>:<port>"` in `compose.yaml`. |

If a browser will hold a login that is also valid outside development (a shared identity provider, a real account), limit it to the app: add `"--allowed-origins", "<app origin>"` to both `command:` lists. Everything else is then refused, and the docs file says which errors that causes on purpose.

## 3. Connect the agents

Merge into existing files; never replace one. Use `localhost` in the URLs, never `127.0.0.1`: the server's DNS-rebind guard answers any other host name with 403.

- **Claude Code**, `.mcp.json`:

  ```json
  {
    "mcpServers": {
      "playwright": { "type": "http", "url": "http://localhost:<port A>/mcp" },
      "playwright-b": { "type": "http", "url": "http://localhost:<port B>/mcp" }
    }
  }
  ```

  and in `.claude/settings.json`: `"enabledMcpjsonServers": ["playwright", "playwright-b"]`, plus `"mcp__playwright__*"` and `"mcp__playwright-b__*"` in `permissions.allow` so browser steps don't prompt.

- **Codex**, `.codex/config.toml`:

  ```toml
  [mcp_servers.playwright]
  url = "http://localhost:<port A>/mcp"
  required = false
  startup_timeout_sec = 5

  [mcp_servers.playwright-b]
  url = "http://localhost:<port B>/mcp"
  required = false
  startup_timeout_sec = 5
  ```

## 4. Start them with each session (if the user said yes)

- **Claude Code**, in `.claude/settings.json`:

  ```json
  {
    "hooks": {
      "SessionStart": [
        { "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.docker/browsers/browsers.sh hook", "timeout": 90 }] }
      ]
    }
  }
  ```

- **Codex**, `.codex/hooks.json`, with `hooks = true` under `[features]` in `.codex/config.toml`:

  ```json
  {
    "hooks": {
      "SessionStart": [
        { "matcher": "startup|resume", "hooks": [{ "type": "command", "command": "\"$(git rev-parse --show-toplevel)/.docker/browsers/browsers.sh\" hook", "timeout": 90 }] }
      ]
    }
  }
  ```

The hook starts the browsers only when Docker is running and the image is already built (the first build takes minutes, too long for a session start), and prints one status line the agent sees. It never fails the session.

## 5. Docs and ignores

- Write `docs/agents/browser-testing.md` from [browser-testing.md](browser-testing.md): the app URL, how logging in works (no login, seeded dev users, or the user logs the browser in), what test data a run may change, and what only a real device can prove.
- Add `qa/` to `.gitignore` unless the user wants test results committed.
- Add a line to the `## Agent skills` block in `AGENTS.md`: `- **Browser testing**: two Playwright MCP browsers in Docker. See docs/agents/browser-testing.md.`

## 6. Prove it

1. `.docker/browsers/browsers.sh up` builds the image (a few minutes the first time) and prints both browsers `up`.
2. `.docker/browsers/browsers.sh hook` prints the same status line.
3. The MCP servers load in a new session only: ask the user to restart the agent (or run `/mcp` in Claude Code), then, with the app running, `browser_navigate` to the app URL in each browser and `browser_snapshot` it. A snapshot of the real app from both is the proof. If the app isn't running yet, say the last step is still open.
