# Guardrails

The baseline every project gets. For each one: detect what already exists, propose the smallest change that closes the gap, confirm, install, then **prove it bites**. A guardrail you haven't seen fail is unverified.

## 1. Git guard

Destructive git commands are denied, and `git push` asks the human first.

- **Claude Code:** copy [assets/guard-git.sh](assets/guard-git.sh) to `.agents/hooks/guard-git.sh` (executable), and merge into `.claude/settings.json`:

  ```json
  {
    "hooks": {
      "PreToolUse": [
        {
          "matcher": "Bash",
          "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.agents/hooks/guard-git.sh" }]
        }
      ]
    }
  }
  ```

- **Codex:** copy [assets/codex-git.rules](assets/codex-git.rules) to `.codex/rules/git-guard.rules`.

Merge into existing settings; never replace a file the project already has.

**Prove it:** `printf '{"tool_input":{"command":"git push --force origin main"}}' | .agents/hooks/guard-git.sh` prints `"permissionDecision":"deny"`, and the same with `git status` prints nothing.

## 2. Secrets stay unread

The agent never reads local secret files. List the ones that exist (`.env`, `.env.local`, `.env.*.local`, key files); `.env.example` stays readable.

- **Claude Code**, in `.claude/settings.json`: `"permissions": { "deny": ["Read(./.env)", "Read(./.env.local)", ...] }`, one entry per file.
- **Codex**, in `.codex/config.toml`:

  ```toml
  default_permissions = "<project>-workspace"

  [permissions.<project>-workspace]
  description = "Edit this repository while keeping local secrets unreadable."
  extends = ":workspace"

  [permissions.<project>-workspace.filesystem.":workspace_roots"]
  ".env" = "deny"
  ```

Also confirm each secret file is in `.gitignore`. A secret file that is tracked by git is a finding to raise with the user immediately, not something to fix quietly.

## 3. Packages are at least five days old

A compromised release is usually caught and pulled within days, so no version younger than five days gets installed. The package managers enforce it from the project's config, for every person and agent; when the newest version is too young they install the newest one that is old enough:

| Tool | Setting | File |
|---|---|---|
| pnpm 10.16+ | `minimumReleaseAge: 7200` (minutes) | `pnpm-workspace.yaml` |
| npm 11.10+ | `min-release-age=5` (days) | `.npmrc` |
| uv | `exclude-newer = "5 days"` | `pyproject.toml`, `[tool.uv]` |

Write the setting for each package manager the repo uses. `new-project.sh` installs the hook below before anything else exists, so the first install (when `/setup-project` creates the app skeleton) has to write the setting first. Yarn and Bun have their own minimum-age settings in recent versions (`npmMinimalAgeGate`, `minimumReleaseAge` in `bunfig.toml`); check the installed version's docs before relying on them. pip has none: recommend uv. Older pnpm or npm ignore the setting silently, so check the versions.

The backstop, for agents:

- **Claude Code:** copy [assets/guard-packages.py](assets/guard-packages.py) to `.agents/hooks/guard-packages.py` (executable) and add it to the `PreToolUse` `Bash` hooks in `.claude/settings.json`, next to the git guard: `"command": "python3 \"$CLAUDE_PROJECT_DIR\"/.agents/hooks/guard-packages.py"`. It denies adding or upgrading packages while that package manager's setting is missing, denies host installs when local dev runs in Docker (the **Toolbox** line in `docs/agents/commands.md` names a prefix, or a `dev.sh` exists), and asks before `npx`, `dlx`, `create`, `uvx`, and pip.
- **Codex:** copy [assets/codex-packages.rules](assets/codex-packages.rules) to `.codex/rules/packages.rules`; it asks before the same commands. With local dev in Docker, change its decisions for adding packages to `forbidden`.
- **CI:** add `python3 .agents/hooks/guard-packages.py --check` to the check, so removing a setting fails the build.

**Prove it:** `--check` prints `ok` for each package manager, and piping `{"tool_input":{"command":"pnpm add left-pad"}}` into the hook with the setting removed prints `"permissionDecision": "deny"` (restore the setting afterwards).

## 4. The check runs on every commit and in CI

Every commit runs the formatter on the staged files, then the full check from `docs/agents/commands.md` (lint, typecheck, tests), as a git pre-commit hook. It runs before the commit rather than after, so a failing commit is stopped instead of reported, and it runs for every commit, whoever or whatever makes it. CI runs the same check on every push. Reuse what exists; add only what is missing:

| Already there | Do |
|---|---|
| A pre-commit setup (`.husky/`, `lefthook.yml`, `.pre-commit-config.yaml`) | Make sure it formats the staged files and runs the full check (or a staged-files subset of it). |
| None, JavaScript or TypeScript only | Husky plus lint-staged, using the repo's package manager. |
| None, Python, or several languages | The `pre-commit` framework with `repo: local` hooks that call the repo's own commands. |
| A CI workflow that runs the check | Nothing. |
| No CI running the check | On GitHub, the `ci-pipeline` workflow (section L). On GitLab, a minimal `.gitlab-ci.yml` that installs dependencies and runs the full check on every push and merge request. |

A check that exists but already fails is the first finding: report it, and agree with the user whether to fix it now or wire the guardrail with the failure noted. Never wire in a check you know is red without saying so.

**The commit message too.** Wire [assets/check-commit-msg.sh](assets/check-commit-msg.sh) (copied to `.agents/hooks/`) as the `commit-msg` hook in the same tool: a `commit-msg` stage hook in `.pre-commit-config.yaml` (and `default_install_hook_types: [pre-commit, commit-msg]`), `.husky/commit-msg`, or a `commit-msg` entry in `lefthook.yml`. If the repo already uses commitlint, keep it and align its config with `docs/agents/git-conventions.md` instead.

**Prove it:** run the pre-commit hook once against the whole repo (`pre-commit run --all-files`, `npx lint-staged` plus the check script, or the equivalent) and show the output; then try a commit with the message `added stuff` and show that the commit-msg hook rejects it.

## 5. Format after every agent edit (Claude Code)

The agent's edits are formatted the moment they land, so diffs stay clean and the commit check rarely fails on formatting.

Copy [assets/format-on-edit.sh](assets/format-on-edit.sh) to `.agents/hooks/format-on-edit.sh` (executable) and fill in its `case` with one line per file type, each running the formatter from `docs/agents/commands.md` on a single file. Merge into `.claude/settings.json`:

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Write|Edit|MultiEdit",
        "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.agents/hooks/format-on-edit.sh" }]
      }
    ]
  }
}
```

Codex edits through patches, which this hook can't see; the pre-commit hook formats its changes.

**Prove it:** mis-indent a line in a tracked source file, pipe `{"tool_input":{"file_path":"<that file>"}}` into the script, and show the diff it leaves (then restore the file).

## 6. Tests can't reach past a module's interface (TypeScript, optional)

Offer this only when the repo is TypeScript with a `packages/` style layout: `dependency-cruiser` rules that make each package's root files its only entry points. Skip it everywhere else.
