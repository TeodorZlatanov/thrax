---
name: docker-dev
description: How this project runs locally in Docker, and the five-day minimum package age. Use before installing, adding, upgrading, or removing a package, running the app, its tests, or any project tool, adding a service, or when a package version is refused for being too new. Applies when docs/agents/commands.md names a Toolbox (./dev.sh, or the project's own runner); the package-age rule applies everywhere.
---

# Local development in Docker

The project's toolchains live in a container, not on this machine. A malicious package runs its install scripts and its code inside a container that has no capabilities, can't escalate, and can write only to the repo and `/tmp`, instead of running on the host with the user's keys and sessions.

## Run everything through the toolbox

The **Toolbox** line in `docs/agents/commands.md` names the command prefix: `./dev.sh` for the kit's setup, or the project's own runner (`./manage.py toolbox`, `make`, ...). The examples below use `./dev.sh`; substitute the project's.

| To | Run |
|---|---|
| Start the app (installs from the lockfiles first) | `./dev.sh up` |
| Add, upgrade, or remove a package | `./dev.sh pnpm add zod`, `./dev.sh uv add httpx`, `./dev.sh npm install x` |
| Run tests, lint, a script, a one-off | `./dev.sh run pnpm test`, `./dev.sh uv run pytest` |
| A shell in the toolbox | `./dev.sh sh` |
| Logs, stop | `./dev.sh logs`, `./dev.sh down` |

Never install packages on the host, even when the host has the tool. When `rtk` is installed, wrap commands with long output (tests, linters, builds, logs) as `rtk err ./dev.sh run pnpm test`: it keeps the errors and the exit code, and `rtk recall <id>` prints the full output. `docs/agents/commands.md` lists the project's commands in their `./dev.sh` form.

## Packages are at least five days old

A compromised release is usually found and pulled within days. So no version younger than five days gets installed, and the project's config enforces it for every person and agent:

| Tool | Setting | File |
|---|---|---|
| pnpm | `minimumReleaseAge: 7200` (minutes) | `pnpm-workspace.yaml` |
| npm | `min-release-age=5` (days) | `.npmrc` |
| uv | `exclude-newer = "5 days"` | `pyproject.toml`, `[tool.uv]` |

When the newest version is too young, pnpm, npm, and uv install the newest one that is old enough, so `add` just works. Report the version you got when it isn't the latest.

- **A task needs a version that is too new** (a fix released yesterday): don't lower the minimum or add an exception yourself. Tell the user the version, its age, and why it's needed; only they approve an exception, and it names that one package (`minimumReleaseAgeExclude` in pnpm, `min-release-age-exclude` in npm, `exclude-newer-package` in uv).
- **Commands that fetch and run the newest version** (`npx`, `pnpm dlx`, `pnpm create`, `uvx`): pin a version at least five days old, e.g. `./dev.sh npx create-vite@<version>`.
- **pip can't hold versions back.** Use uv.
- **Toolchain pins** (Node, pnpm, uv, base images in `.docker/dev/dev.Dockerfile`): bump them on purpose, to releases at least five days old.

## Changing the setup

- **A new service** (a worker, a database): add it to `compose.yaml` with the `<<: *dev` block (or the service's own image for databases), its port bound to `127.0.0.1`, and the `dev` profile.
- **A tool the image lacks**: add it to `.docker/dev/dev.Dockerfile`, pinned, then `./dev.sh up` rebuilds.
- Keep `node_modules/`, `.venv/`, and `.cache/` gitignored; the containers write them.
