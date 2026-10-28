# Setting up local development in Docker

`/setup-project` follows this when the user agrees to run local development in Docker. The result: one image with the project's toolchains, a `compose.yaml` whose containers run as the user with no capabilities, and `./dev.sh` as the single entry point. Propose the change as one list, write what the user accepts, then prove it.

## 0. Preconditions

- `docker info` works, and `docker compose version` is 2.20 or later. If not, say so and stop.
- The stack is known: from the code, or from the signed-off `docs/blueprint/tech.md` in a new project (`/setup-project` runs after the sign-off, and creates the app skeleton through `./dev.sh` once this setup is in place).
- The project doesn't already run in Docker through a runner of its own. If it does, keep that runner, record it as the **Toolbox** in `docs/agents/commands.md`, and stop here.

## 1. Files

Copy from this skill's `setup/` folder:

| From | To |
|---|---|
| `dev.Dockerfile` | `.docker/dev/dev.Dockerfile` |
| `compose.yaml` | `compose.yaml` at the root; if one exists, merge the `x-dev` block and the services into it |
| `dev.sh` | `dev.sh` at the root, executable |

Then fit them to the stack:

- **Dockerfile:** drop the toolchain the project doesn't use (uv or pnpm). Keep the base image's Node major in step with the project's `engines` or `.nvmrc`. Uncomment the compiler line only when a package needs to build native code.
- **compose.yaml:** replace the example `web` and `api` services with the project's own: their commands (dev servers must listen on `0.0.0.0`), ports bound to `127.0.0.1`. Databases and caches use their official images with the `dev` profile and a named volume for data.
- **dev.sh:** add a shorthand for any other tool the project runs often.
- **.gitignore:** `node_modules/`, `.venv/`, `.cache/`.
- **.dockerignore** is not needed: the image copies nothing from the repo.

On macOS, packages with native binaries are built for Linux inside the container, so the host's editor tooling may need its own install; say so if the user is on a Mac.

## 2. The five-day minimum

Write the setting for every package manager the project uses, before anything is installed. `.agents/hooks/guard-packages.py --check` (from the guardrails) reports what is missing:

- pnpm: `minimumReleaseAge: 7200` in `pnpm-workspace.yaml` (create the file with just that line in a single-package repo).
- npm: `min-release-age=5` in `.npmrc`.
- uv: `exclude-newer = "5 days"` under `[tool.uv]` in `pyproject.toml`.

## 3. Commands

Write `docs/agents/commands.md` in the `./dev.sh` form: `./dev.sh up` to run the app, `./dev.sh run pnpm test`, `./dev.sh uv run pytest`, and so on. Pre-commit hooks can call the same tools directly. CI (`ci-pipeline`) runs the same commands without the prefix, on a fresh VM with the same pinned toolchain.

## 4. Prove it

1. `./dev.sh up` builds the image, installs from the lockfiles, and starts the app; `./dev.sh logs` shows it serving.
2. `./dev.sh run id -u` prints the user's own id, and files the containers wrote are owned by the user.
3. Adding a package through `./dev.sh` records a version at least five days old (the lockfile shows which).
