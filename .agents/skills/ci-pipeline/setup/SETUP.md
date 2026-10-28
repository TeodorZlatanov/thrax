# Setting up CI

`/setup-project` follows this once the project has real commands (`docs/agents/commands.md`). The result: one workflow, `.github/workflows/ci.yml`, that runs the project's check on every pull request and push to main, one required check (**All checks passed**), and Dependabot keeping the pins fresh. Propose the change as one list, write what the user accepts, then prove it.

GitHub only. On GitLab, write a `.gitlab-ci.yml` that runs the same check in the same order (secrets, conventions, the stack's check), with images pinned by digest, and say that the rest of this file doesn't apply.

## 0. Explore

- Existing workflows in `.github/workflows/`. **A workflow that already runs the check stays.** Read it against [the rules](../SKILL.md#changing-a-workflow) and propose only what it lacks (pinned actions, `permissions`, a gate job, the secrets scan, the workflows job), one item at a time. Never replace a working pipeline wholesale.
- The stack and its commands, from `docs/agents/commands.md`.
- Services the tests need (a database, a cache), from `compose.yaml` and the test setup.
- Whether the repo is on GitHub and public or private (`gh repo view --json visibility`), and the user's plan, for the ruleset step.

## 1. The workflow

Copy [ci.yml](ci.yml) to `.github/workflows/ci.yml`, then fit it to the project:

- **Stack jobs:** keep `node`, `python`, or both; delete the other. Replace their check steps with the project's own commands from `docs/agents/commands.md`, without the toolbox prefix: CI runs on a fresh VM, so the setup actions install the same pinned toolchain the dev image has. A stack the template doesn't cover (Go, Rust) gets a job of the same shape: checkout, the pinned setup action, a frozen install, then format check, lint, typecheck, test.
- **Services:** add a `services:` block to the job whose tests need them, with the same major version as `compose.yaml` and a health check:

  ```yaml
  services:
    postgres:
      image: postgres:18
      env: { POSTGRES_USER: app, POSTGRES_PASSWORD: app, POSTGRES_DB: app }
      ports: ["5432:5432"]
      options: >-
        --health-cmd "pg_isready -U app" --health-interval 5s --health-timeout 5s --health-retries 12
  ```

- **Conventions job:** keep the commit check only when the commit-msg hook (guardrail 4) is installed; keep the title check only with the kit's `[TYPE] Area: summary` titles and a merge method other than squash. With squash merges the title becomes the commit on main, so check it with `check-commit-msg.sh` instead. A project with its own formats checks them its own way or not at all.
- **Several apps in one repo** and CI getting slow: add a `changes` job with `dorny/paths-filter` (pinned) and give each stack job `if:` on its output. The gate job already counts skipped jobs as passed. Don't add this before it is needed.
- **Every job is in `all-green`'s `needs`.**

Write the workflows check into `docs/agents/commands.md` as a **CI** row, so it runs locally before a workflow change is pushed:

```
docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:<pin> && docker run --rm -v "$PWD:/repo:ro" -w /repo ghcr.io/zizmorcore/zizmor:<pin> --offline .github
```

## 2. Dependabot

Copy [dependabot.yml](dependabot.yml) to `.github/dependabot.yml`, keeping only the ecosystems the project uses, and only the Dockerfile directories that exist. The seven-day cooldown keeps every proposal past the five-day package-age minimum (zizmor asks for seven).

## 3. Prove it

1. Run the workflows check locally; it passes.
2. Run each stack job's commands locally through the toolbox; they pass. A check that is already red is a finding: report it, and agree whether to fix it first.
3. Ask before pushing. On yes, push a branch, open a draft pull request with `/open-pr`, and watch the run (`gh run watch`). Every job passes, and **All checks passed** is green.

## 4. Protect the main branch

Ask: "Require **All checks passed** and a pull request for every change to main?" Recommend yes for any project with more than one person or with a deploy. On yes:

```bash
gh api -X POST "repos/{owner}/{repo}/rulesets" --input .agents/skills/ci-pipeline/setup/ruleset.json
```

It blocks deleting and force-pushing main, requires a pull request (with no required approvals, so a solo developer isn't locked out; raise `required_approving_review_count` for a team), and requires the gate job. Rulesets on a private repository need a paid plan; if the call is refused for that reason, say so and move on.

With more than one person, also offer `.github/CODEOWNERS` naming who reviews `.github/**` and the guardrail files (`.agents/hooks/**`, `.claude/settings.json`), since a change there can switch a check off.
