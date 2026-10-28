---
name: setup-project
description: "Adapt agent-kit to this repo in one run: agent instruction files, issue tracker, domain docs, conventions, local dev in Docker, the app skeleton (new projects), commands, blueprint, design pack, browser testing, guardrails, CI and releases, and token use. In a new project, run it after the blueprint is signed off; in an existing one, right after installing the kit. Re-run it to check or change any part."
disable-model-invocation: true
---

# Setup Project

The kit's skills are generic. They adapt to a project by reading its **config**: `AGENTS.md`, the files under `docs/agents/`, the rules in `.agents/rules/`, `GLOSSARY.md`, and ADRs. This skill writes that config, once, against a project that has real code and real commands.

This is a prompt-driven setup, not a script. Explore first, present what you found, confirm each section with the user, then write. **Adopt before you impose:** where the project already has a way of doing something (a commit style, a docstring style, issue templates, a dev runner, a pre-commit setup), record and keep it; the kit's defaults fill only the gaps. Re-running this skill is how the user checks or changes the setup: compare what exists with the repo and the seed files, report drift, change only what the user agrees to.

## 0. When to run it

- **A new project** (created with `new-project.sh`): after `/explore-idea`, `/write-blueprint`, and the sign-off, because the signed-off `docs/blueprint/tech.md` names the stack everything here depends on. `new-project.sh` already put in the rails that need no answers (the git guard, the package-age guard, unreadable `.env` files, no AI attribution). If the repo has no application code and no signed-off `tech.md`, say so, point to `/explore-idea` and `/write-blueprint`, and stop.
- **An existing project:** right after `install.sh`.

## 1. Explore

Read what exists; assume nothing:

- `git remote -v`: GitHub, GitLab, or neither.
- `AGENTS.md`, `CLAUDE.md`: which exist, which is a symlink, whether either has an `## Agent skills` section.
- `.agents/skills/` and `.claude/skills`: the kit's install, and skills the project had before it.
- `docs/agents/` (this skill's earlier output), `docs/blueprint/` (and whether it is signed off), `GLOSSARY.md`, `docs/adr/`.
- **The stack and its commands:** `package.json` scripts, `packageManager` field, and lockfile; `pyproject.toml`; `Makefile`, `justfile`, `Taskfile.yml`, `manage.py`, `scripts/`; `compose.yaml` or `docker-compose*`; `Cargo.toml`, `go.mod`; and the CI workflows that already run them.
- **How it runs today:** on the host, or in Docker through a runner of its own (a compose file with app services plus a wrapper such as `manage.py stack`, `make dev`, or a `dev.sh`).
- **Existing conventions:**
  - commits: `git log -50 --format=%s` (Conventional Commits, another prefix style, or none), and any commitlint config;
  - pull requests and issues: `gh pr list --state merged -L 20` and `gh issue list --state all -L 20` titles (or the `glab` equivalents), labels in use, `.github/ISSUE_TEMPLATE/`, `.github/pull_request_template.md`;
  - code: `.agents/rules/`, `.claude/rules/`, `CONTRIBUTING.md`, `CODING_STANDARDS.md`, a style guide, and the docstring or doc-comment style the code actually uses (read a few files per language);
  - linters and formatters with their configs.
- **Guardrails:** `.claude/settings.json`, `.codex/`, `.husky/`, `lefthook.yml`, `.pre-commit-config.yaml`, CI workflows, `.gitignore`, and which secret files (`.env*`, keys) exist.
- **Versions:** the package managers that will install packages (host or container): pnpm 10.16+ and npm 11.10+ honour the five-day minimum; older ones ignore it silently.
- Monorepo signals: `pnpm-workspace.yaml`, a `workspaces` field, populated `packages/*`.

**Done when** you can state, for every section below, what exists, what the project already does its own way, and what is missing.

## 2. Sections

Summarise the findings, then take the sections in order: one section, one answer, then the next. Lead each with your recommended answer, worded so "yes" accepts it. Skip a section that exploration already settled, saying so in one line.

**A. Agent instruction files.** `AGENTS.md` is the real file and `CLAUDE.md` is a symlink to it, so Claude Code and Codex read the same instructions.

- Neither exists: create `AGENTS.md` and the symlink.
- Only `AGENTS.md`: add the symlink.
- Only a real `CLAUDE.md`: propose moving it to `AGENTS.md` (`git mv`) and symlinking `CLAUDE.md` back to it.
- Both are real files: show the user how they differ and ask which content survives. Never merge or delete either without their answer.

Also confirm `.claude/skills` is a symlink to `../.agents/skills`. If it is a real directory holding the project's own skills, propose moving them into `.agents/skills/` first.

**B. Issue tracker.** Where issues live. Recommend GitHub when a remote points at GitHub, GitLab for a GitLab remote, otherwise local markdown under `.scratch/`. Other trackers (Jira, Linear): ask for a one-paragraph description of the workflow and record it as prose. Write `docs/agents/issue-tracker.md` from [issue-tracker-github.md](issue-tracker-github.md), [issue-tracker-gitlab.md](issue-tracker-gitlab.md), or [issue-tracker-local.md](issue-tracker-local.md).

**C. Domain docs.** Single-context (one root `GLOSSARY.md` plus `docs/adr/`) unless exploration found monorepo signals; only then offer multi-context. Write `docs/agents/domain.md` from [domain.md](domain.md). Don't create `GLOSSARY.md` or ADRs now: `glossary-and-decisions` creates them when the first term or decision is settled.

**D. Conventions.** How code, comments, docs, commits, pull requests, and issues are written. Present what the project already does next to the kit's default for each, and recommend keeping the project's way wherever it has one:

- **Code rules** go in `.agents/rules/`, with `.claude/rules` linked to `../.agents/rules` (Claude Code loads a rule when it touches a file matching its `paths:`; Codex reads them through the `## Agent skills` block).
  - No rules yet: copy [rules/code.md](rules/code.md), [rules/comments-and-docs.md](rules/comments-and-docs.md), and [rules/writing.md](rules/writing.md).
  - The project has rules or a style guide: merge what the kit adds into the existing files instead of adding near-duplicates, and never contradict them. A project rule on the same topic wins.
  - The code consistently uses a docstring or doc-comment style (Google, NumPy, JSDoc with `@param`): record that style in `comments-and-docs.md` in place of the kit's, so new code matches the old.
- **Git conventions:** write `docs/agents/git-conventions.md` from [git-conventions.md](git-conventions.md).
  - Commit format: the history's style when it has a consistent one. When it doesn't, or uses Conventional Commits already, the kit's default.
  - PR and issue title formats: the ones recent PRs and issues use; the kit's `[TYPE] Area: summary` only where there's no pattern.
  - Scopes and areas: from the feature or domain folders.
  - Ask: the merge method, labels (the ones in use, or none), and the private channel for vulnerability reports.
  - Commits, PRs, and issues never carry AI attribution. Set `"attribution": {"commit": "", "pr": ""}` and `"includeCoAuthoredBy": false` in `.claude/settings.json`, if `new-project.sh` hasn't.
- **Templates:**
  - GitHub without templates: copy [assets/github/](assets/github/) to `.github/` (issue forms for bug, feature, task, security, performance, tech debt, and docs; the PR template; `config.yml` with its placeholders filled in).
  - GitHub with templates: keep them. Offer only the forms for types the project has no form for, adapted to its style, and leave its PR template alone.
  - GitLab: the same sections as `.gitlab/issue_templates/*.md` and `.gitlab/merge_request_templates/default.md`, with the same keep-what-exists rule. Local markdown issues: `create-issue` uses the sections directly.
- The commit-msg hook that enforces the commit format is part of the guardrails (K.4), and only goes in when the format is the kit's or the hook can express the project's.

**E. Local dev in Docker.** The app and every package install run in containers instead of on this machine, so a malicious package can't reach the user's keys and sessions.

- **The project already runs in Docker through its own runner:** keep it. Don't add `dev.sh` or a second compose setup. Record the runner as the toolbox in `docs/agents/commands.md` (step G) and check the five-day minimum also applies inside its containers.
- **It doesn't:** recommend it. On yes, follow `.agents/skills/docker-dev/setup/SETUP.md`: one image with the toolchains, a `compose.yaml` whose containers run as the user, and `./dev.sh` as the single entry point. In an existing project, offer it as an alternative next to the current host workflow rather than replacing it, and say what changes for the people who work on it.
- On no, or without Docker, the five-day minimum (K.3) still applies on the host.

**F. The app skeleton** (new projects only). Create the app on the stack the signed-off `tech.md` names, so every later section has real code and real commands:

1. Write the five-day package minimum for the stack's package manager (K.3), before anything is installed.
2. Scaffold through the toolbox when local dev runs in Docker (`./dev.sh pnpm create vite@<version older than five days> ...`), otherwise on the host. Pin scaffolding tools to versions at least five days old.
3. Wire the lint, format, typecheck, and test tools the stack uses, with one real test that passes, and the app starting with one screen or endpoint.
4. Commit it in the convention from D.

Stage 1 of `plan.md` then starts on features, not setup.

**G. Commands.** Fill `docs/agents/commands.md` from [commands.md](commands.md) with the commands the repo actually has. Prefer the repo's own task runner over raw tool calls. Write the **Toolbox** line: the command prefix that runs package commands in a container (`./dev.sh`, `./manage.py toolbox`), or `none`; the package guard reads it. Run each command that is fast and safe (lint, typecheck, a single test file) once, and report any that fail: a broken check is a finding, not a detail. Don't run anything destructive or slow without asking.

**Done when** every row holds a command you have seen exist (or ran), or `none`.

**H. Blueprint.** The six pre-build documents.

- **New project:** whole-product mode; the blueprint is already written and signed off.
- **Existing project:** per-feature mode. Before the first feature, `/write-blueprint` writes a **baseline**: the six documents describing the product as it exists, as a map (breadth first, detail only where the code is complex or risky), which the user confirms is accurate. Each feature after that updates only the documents it touches. Data and access is the one never to skip.

Ask who signs off (name and role). Write `docs/agents/blueprint.md` from [blueprint.md](blueprint.md).

**I. Design pack.** Only when the project has a user interface and `.agents/skills/ui-review/` doesn't exist (a new project chose it with `new-project.sh --pack design`). It adds the UI and UX skills, and `ui-review` becomes the Interface axis of `code-review`. Install with `~/src/agent-kit/scripts/install.sh . --pack design` (ask where the kit is if it isn't there); the new skills load in the next session. In an existing UI, `ui-visual-direction` works in Extension mode: it records the design that exists rather than proposing a new one. Skip the pack for a backend, CLI, or library.

**J. Browser testing.** Only with the design pack and a UI that runs locally. Ask: "Set up two Playwright browsers in Docker, so the agent can test the running app (and two users at once)?" Recommend yes. On yes, follow `.agents/skills/ui-browser-test/setup/SETUP.md`.

**K. Guardrails.** Work through [GUARDRAILS.md](GUARDRAILS.md): the git guard, unreadable secrets, the five-day minimum package age, the full check (format, lint, typecheck, tests) and the commit message format on every commit and in CI, and formatting after every agent edit. Keep what `new-project.sh` or the project already installed; propose each missing item as a short list of changes, install what the user accepts, and prove each one bites.

**L. CI and releases.** GitHub only; on GitLab, the minimal pipeline from K.4. Take the parts in order, each with its own yes:

1. **CI:** "Run the full check, a secrets scan, and a workflow lint on every pull request, with one required check?" Recommend yes. Follow `.agents/skills/ci-pipeline/setup/SETUP.md`. An existing pipeline that runs the check stays; only what it lacks is proposed.
2. **Production images:** only when the project ships as container images (`tech.md` says so, or production Dockerfiles exist). Follow `.agents/skills/container-images/setup/SETUP.md`.
3. **Releases:** when the project ships versions (a deployed app, a package, images). Follow `.agents/skills/release/setup/SETUP.md`. An existing release process stays, and `/release` only writes its notes. A new project with nothing to ship yet can skip this; `/release` offers it the first time it runs.

**M. Token use.** What the agent reads costs money and attention, so keep it small. Take these in order; most are already true after the sections above:

1. **Short instruction files.** `AGENTS.md` stays under about 200 lines: pointers, not detail (the detail lives in `docs/agents/` and in skills, which load only when used). Codex stops reading project instructions at 32 KiB.
2. **Compact instructions.** Add the `## Compact instructions` section shown in step 3 to `AGENTS.md`. Claude Code follows it when it compacts a long session, and Codex reads it with the rest of the file.
3. **Command output:** check `command -v rtk`. Without it, ask: "Install rtk on this machine? It shrinks git, test, lint, and log output before the agent reads it, through a hook in your global Claude Code and Codex settings, with telemetry off." Don't recommend either way; it changes the user's whole machine, not just this repo. On an explicit yes, run `~/src/agent-kit/scripts/install-tools.sh --only rtk --yes` (the `--yes` is their answer; without it the script asks in the terminal, or installs nothing). On no, skip it. Its hook doesn't rewrite commands run through the toolbox, so with local dev in Docker the block's **Token use** line tells the agent to wrap noisy toolbox commands in `rtk err`. Its savings are the maintainers' measurement of output size; independent tests of earlier versions found the bill moved only a few percent either way, so judge it by `npx ccusage@20.0.34 daily` over a week, not by `rtk gain`.
4. **Code intelligence** (Claude Code): offer the official language-server plugin for each language the project uses (`typescript-lsp`, `pyright-lsp`, `gopls-lsp`, `rust-analyzer-lsp`, and others, from `claude-plugins-official`), installed with `/plugin install <name>@claude-plugins-official`. It needs the language server on the host (`typescript-language-server`, `pyright`), so skip it when the toolchain lives only in the Docker toolbox. Its value is jump-to-definition and errors shown after each edit, not fewer tokens.
5. **A code index, only for a large codebase** (thousands of files) where the agent spends many turns finding code: offer one local index (Serena, codegraph, or codebase-memory-mcp) as an MCP server, pinned to a release at least five days old, with no cloud embeddings. On a small repo these cost more tokens than they save. Never two at once.

## 3. Confirm, then write

Show the drafts together: the `## Agent skills` block, every `docs/agents/*.md` file, the rules, and the guardrail changes. Let the user edit, then write.

Add the block to `AGENTS.md`, replacing an existing `## Agent skills` block in place and leaving the rest of the file alone. Keep it to pointers; the detail lives in the files it names:

```markdown
## Agent skills

Installed from agent-kit into `.agents/skills/` (`.claude/skills` links to it). The user runs `/skill-guide` to choose a skill.

- **Commands**: how to install, run, lint, typecheck, and test. See `docs/agents/commands.md`.
- **Conventions**: before editing a file, read every rule in `.agents/rules/` whose `paths:` match it (Claude Code loads them itself). New and changed code follows them; untouched code is cleaned up only in its own commit. Commits, pull requests, and issues follow `docs/agents/git-conventions.md`, through the `commit`, `/open-pr`, and `create-issue` skills.
- **Packages**: no version younger than five days is installed; the package managers enforce it from the project's config. [With a toolbox:] Package commands, the app, and its tests run in Docker through `<toolbox>`, never on the host (`docker-dev`).
- **Issue tracker**: [one line]. See `docs/agents/issue-tracker.md`.
- **Domain docs**: [single- or multi-context]. See `docs/agents/domain.md`.
- **Design**: [only with the design pack] UI work follows the signed-off `docs/blueprint/design-brief.md`; `code-review` adds an Interface axis (`ui-review`) when a diff touches UI.
- **Browser testing**: [only when set up] two Playwright MCP browsers in Docker test the running app (`ui-browser-test`). See `docs/agents/browser-testing.md`.
- **CI and releases**: [only when set up] `.github/workflows/ci.yml` runs the full check on every pull request, and **All checks passed** is the required check (`ci-pipeline`). [With images:] Production images follow `container-images`. [With releases:] `/release` cuts a version; pushing the tag runs `release.yml`.
- **Token use**: start each task in a fresh session (`/clear`); between phases prefer `/handoff` and a fresh session to compacting one long session again. Search code with `rg`, or `ast-grep` for code shapes (a call, a function signature), and read the lines you need, not whole files. [With rtk and a toolbox:] Wrap noisy toolbox commands as `rtk err <toolbox> run <command>`; `rtk recall <id>` prints the full output when the summary isn't enough.
- **Blueprint**: [mode; who signs off]. Work that adds or changes features, screens, stored data, roles, or integrations needs a 6/6 `check-blueprint` before it is broken into tasks or built. See `docs/agents/blueprint.md`.
```

Omit the design line without the design pack, the browser testing line when section J was skipped, and the CI line when section L was.

Then, as its own section after the block:

```markdown
## Compact instructions

When compacting, keep: the task and its acceptance criteria, decisions made and why, files changed or about to change (paths), commands that failed and how they were fixed, and open questions. Drop: full file contents and command output that can be re-read, and exploration that led nowhere.
```

## 4. Done

Tell the user:

- what was written, what was kept as the project already had it, and which guardrails were proven;
- the next step: in a new project, `/write-spec` for stage 1 of `plan.md`; in an existing one, `/explore-idea` then `/write-blueprint` for the first feature (which writes the baseline first); `/skill-guide` when unsure;
- that the `docs/agents/*.md` files and `.agents/rules/` are theirs to edit directly;
- how to adapt a skill: change the config first. Only when no config file can express what the project needs, edit the skill's copy in `.agents/skills/`. The kit's installer sees the local edit and keeps it on update.
