---
name: container-images
description: How this project's production container images are built and checked. Use when writing or changing a production Dockerfile, its base image, what goes into an image, the image checks (hadolint, structure tests, Trivy), or when an image scan fails. Not for the local dev image (that is docker-dev).
---

# Production container images

A production image holds the built app and what it needs to run, nothing else, and runs as an unprivileged user. The images live in `.docker/prod/`: one Dockerfile per image, `images.conf` listing them, `tests/<name>.yaml` saying what each must be, and `images.sh` running the checks. CI builds every image on a pull request and fails on any check; the release workflow builds them again, checks them, signs them, and publishes them.

## Writing a Dockerfile

- **Two stages at least.** The build stage has the toolchain, the dev dependencies, and the source; the runtime stage copies only the built output and the production dependencies. No compilers, package managers, or test files reach the runtime. Remove what the base image ships and the app doesn't use (pip in a Python image, npm, corepack, and yarn in a Node image): each is something more to patch, and something more an attacker can run.
- **Bases pinned by version and digest**, as `ARG` lines at the top: `ARG NODE_IMAGE=node:24.21.0-trixie-slim@sha256:...`. Pick a release at least five days old (`docker buildx imagetools inspect <image:tag>` gives the digest). Dependabot proposes the bumps. Prefer `-slim` or distroless bases; Alpine only when the app is known to work with musl.
- **Upgrade the distribution's packages in the runtime stage** (`apt-get upgrade`, `apk upgrade`): a pinned base is frozen at its build date, and the security fixes published since are what the scanner would otherwise fail on.
- **Unprivileged, numeric user:** `USER 10001:10001` as the last instruction before `CMD`. The app listens on a port above 1024 and writes only to `/tmp` or a mounted volume, so it runs with a read-only root filesystem and no capabilities.
- **Installs are frozen**, from the lockfile, copied before the source so a code change doesn't reinstall dependencies; cache mounts (`RUN --mount=type=cache,...`) keep rebuilds fast.
- **No secrets in the image.** Not in `ENV`, `ARG`, or a copied file: build args and layers are readable by anyone who pulls the image. A build that needs a token uses `RUN --mount=type=secret`. `.dockerignore` excludes `.git`, `.env*`, `node_modules`, `.venv`, and caches.
- **Labels:** `org.opencontainers.image.source`, `.version`, and `.revision` from the `VERSION` and `REVISION` build args, so a running image says what it is.
- `CMD` in exec form (`["node", "dist/server.js"]`), one process per container. A static frontend is built in the first stage and served by an unprivileged web server image (`nginxinc/nginx-unprivileged`), with security headers in its config.

[setup/node.Dockerfile](setup/node.Dockerfile) and [setup/python.Dockerfile](setup/python.Dockerfile) are worked examples of these rules.

## The checks

| Check | Command | Fails when |
|---|---|---|
| Lint | `.docker/prod/images.sh lint` | hadolint finds a problem not ignored in `.docker/prod/hadolint.yaml` |
| Structure | `.docker/prod/images.sh test` | the image breaks its spec in `tests/<name>.yaml`: the wrong user, port, or command, a missing file, or a file that must not be there (a compiler, `.env`) |
| Vulnerabilities | `.docker/prod/images.sh scan` | Trivy finds a HIGH or CRITICAL vulnerability that has a fix |
| SBOM | `.docker/prod/images.sh sbom` | (never; it writes `reports/sbom-<name>.spdx.json`) |

Build first with `.docker/prod/images.sh build`. Every tool runs from an image pinned by digest.

When the scan fails, fix it in this order: bump the base image to a release that has the fix, upgrade the dependency that carries it, remove the package if the runtime doesn't need it. Only when none of these is possible yet, add the CVE to `.docker/prod/trivyignore` with an expiry date (`CVE-2026-12345 exp:2026-12-31`) and a comment saying why, and tell the user. Never raise the severity threshold, drop `--exit-code`, or skip the scan.

A new image: add its line to `images.conf`, write its `tests/<name>.yaml` (start from [setup/structure-test.yaml](setup/structure-test.yaml)), and run all four checks.

## Setup

`/setup-project` sets this up by following [setup/SETUP.md](setup/SETUP.md) when the project ships as container images.
