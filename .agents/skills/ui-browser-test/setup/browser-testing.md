# Browser testing

How a coding agent drives this project's UI in a real browser. The `ui-browser-test` skill reads this file; keep it current when the app's URL, login, or test users change.

## The browsers

| MCP server | Port | Use |
|---|---|---|
| `playwright` | <port A> | The default browser, and user A in two-user tests |
| `playwright-b` | <port B> | A second, fully separate browser: user B in two-user tests |

Both run in Docker (`.docker/browsers/`). Start, stop, or reset them with `.docker/browsers/browsers.sh up|down|reset`. <One line: whether a session-start hook starts them automatically.>

## Reaching the app

- **App URL, from inside the browsers:** `<e.g. http://web:5173 (compose service), http://host.docker.internal:5173 (app on the host), or http://localhost:5173 (forwarded with FORWARD_PORTS)>`
- **How to start the app:** see `docs/agents/commands.md`.
- <Anything the dev server needs to accept that host, e.g. Vite's `server.allowedHosts`.>
- <Origins the browsers are limited to (`--allowed-origins`), if any, and the errors that limit causes on purpose.>

## Logging in

<One of:>
- There is no login.
- Seeded development users, all with password `<dev password>`: <table of email, role, and what each one is for>.
- The user logs in. The agent never asks for, reads, or types real credentials: when a page lands on the login screen, it stops and asks the user to log the browser in (<the command or steps>).

## Test data and side effects

<What a test may create or change, and what to clean up afterwards. Whether the local data is a copy of anything real.>

## What only a real device can prove

<For example: iOS Safari's engine, installing as a PWA, push notifications. A container-browser pass does not cover these.>

## Selector notes

<Project-specific gotchas: duplicate labels, test ids to prefer, panels that animate in.>
