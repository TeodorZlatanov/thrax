---
name: ci-pipeline
description: How this project's CI runs and how to change it safely. Use when a CI run fails, when adding or changing a job, a service, a tool, or an action in .github/workflows/, when bumping pinned versions, or when reviewing a change to a workflow file.
---

# CI pipeline

CI runs the same check as the pre-commit hook (format, lint, typecheck, tests from `docs/agents/commands.md`), plus what only makes sense on a server: a secrets scan over the whole history, a lint of the workflows themselves, and the commit and pull request formats. One job, **All checks passed**, depends on every other one, and it is the only check branch protection requires. The workflow lives in `.github/workflows/ci.yml`; `docs/agents/commands.md` says which jobs exist.

## A red run

1. Read the failure, not the summary: `gh run list --branch <branch> -L 5`, then `gh run view <id> --log-failed`.
2. Reproduce it locally with the project's own command, through the toolbox when there is one (`./dev.sh run pnpm test`). CI and local run the same commands, so a failure that only happens in CI points at a difference (a missing env var, a service, the lockfile, a pinned version): find it.
3. Fix the cause in the code or the config, then push. A flaky test is a bug: fix it or file it with `create-issue` and say so; don't add retries to make it pass.

Never make a run green by skipping or weakening a check: no `continue-on-error`, `|| true`, `--no-verify`, deleted tests, or a narrower path filter, unless the user asks for exactly that.

## Changing a workflow

- **Add the job to `all-green`'s `needs`.** A job missing from that list can fail without blocking a merge.
- **Pin every action to a full commit SHA**, with the version as a comment: `uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`. Resolve the SHA with `gh api repos/<owner>/<repo>/commits/<tag> --jq .sha`, from a release at least five days old. A tag can be moved to malicious code; a SHA can't.
- **Pin every tool:** a container image by version and digest (`image:1.2.3@sha256:...`), or a release binary by version and SHA-256 checksum. Never `curl | sh`, `latest`, or an unpinned `npx`/`uvx`.
- **Least privilege:** the workflow sets `permissions: contents: read`; a job that needs more (publishing packages, writing a release, OIDC) asks for it in its own `permissions` block. Checkouts use `persist-credentials: false` unless a later step pushes.
- **Untrusted text never goes straight into a script.** Pull request titles, branch names, commit messages, and issue bodies are attacker-controlled: pass them through `env:` and use `"$VAR"`, never `${{ github.event.pull_request.title }}` inside `run:`. Don't use `pull_request_target` or `workflow_run` to run code from a pull request.
- **Secrets** come from repository or environment secrets, never from the repo. Prefer OIDC (`id-token: write`) to long-lived cloud keys. A job that runs on pull requests from forks gets no secrets, so it shouldn't need any.
- **Installs are frozen** (`pnpm install --frozen-lockfile`, `npm ci`, `uv sync --locked`), so CI tests exactly what the lockfile says, and the five-day minimum in the project's config already applied when the lockfile was written.
- **Services** (a database, a cache) run as job `services:` with a health check, on the same major version as `compose.yaml`.
- The workflows job (actionlint and zizmor) checks every change to `.github/`; run it locally before pushing: the commands are in `docs/agents/commands.md`.

## Keeping pins fresh

Dependabot (`.github/dependabot.yml`) opens grouped pull requests for actions, packages, and base images, with a seven-day cooldown, so it never proposes a version younger than the project allows. Review them like any other change: read the release notes of a major bump, and let CI decide.

## Setup

`/setup-project` sets CI up by following [setup/SETUP.md](setup/SETUP.md); re-run that file's steps to add what a project is missing.
