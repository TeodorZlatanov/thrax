# Browser testing

How a coding agent drives this project's UI in a real browser. The `ui-browser-test` skill reads this file; keep it current when the app's URL, login, or test users change.

## The browsers

| MCP server | Port | Use |
|---|---|---|
| `playwright` | 8931 | The default browser |
| `playwright-b` | 8932 | A second, fully separate browser, for comparing two views side by side |

Both run in Docker (`tools/browsers/`). Start, stop, or reset them with `tools/browsers/browsers.sh up|down|reset`. A Claude Code session-start hook starts them automatically once the image is built.

## Reaching the app

- **App URL, from inside the browsers:** `http://localhost:8080`, the same as on the host. Each browser forwards its own `localhost:8080` to the `caddy` service (`FORWARD_PORTS` in `tools/browsers/compose.yaml`), so Vite sees a `localhost` host.
- **How to start the app:** `./manage.py up` (see `docs/agents/commands.md`).
- The 3D globe (from Stage 1) needs WebGL; headless Chromium renders it in software, which is slower but correct.
- No `--allowed-origins` limit: a session of this local Thrax is worth nothing anywhere else.

## Logging in

- Every screen needs a session (from milestone 17). Ask the user to sign the test browser in, or for an invitation from the Accounts screen to test with. Never create the first account on the user's own Thrax, or reset a password there, without asking: the first account holds every role.
- What a screen offers depends on the role the session acts as. The account button at the foot of the rail changes it for someone who holds both.
- A session lasts 7 days and survives a restart of the browsers, which keep their profile; `browsers.sh reset` signs them out.

## Test data and side effects

Nothing a browser test does changes stored data in milestone 1: element sets and the clock state are written by the services, not through the UI. Display preferences live in each browser's own localStorage; `browsers.sh reset` clears them.
