# Git conventions

How commits, branches, pull requests, and issues are written in this repo. The `commit`, `open-pr`, and `create-issue` skills follow this file; the commit-msg hook enforces the commit format.

## Everywhere

- No emojis. No em dashes or double hyphens; use a comma, a colon, or a new sentence.
- Plain language a newcomer can follow. Describe behaviour, not the conversation that led to it ("as discussed", "per the user").
- No AI attribution: no `Co-Authored-By:` trailer for an agent and no "Generated with ..." line, in commits, pull requests, or issues. The commit-msg hook rejects them in commits.

## Scopes and areas

The parts of this codebase, used as commit scopes (lower case) and as PR and issue areas (Capitalized):

<One line per scope, named after the feature or domain folders: `auth`, `billing`, `notes`, ... plus cross-cutting ones: `ui`, `db`, `ci`, `deps`, `docs`, `config`.>

A change spanning several uses the most significant one.

## Commits

```
<type>(<scope>): <summary>

<body: why the change was needed, and anything a reviewer can't see in the diff>
```

- **Types:** `feat` (new behaviour), `fix` (a bug), `refactor` (no behaviour change), `perf`, `test`, `docs`, `chore` (tooling, dependencies, config), `ci`, `build`, `style` (formatting only), `revert`.
- **Summary:** imperative ("add", not "added"), lower case, no trailing period, the whole first line at most 72 characters.
- **Body:** wrap at 72. Required when the why isn't obvious from the summary. Reference issues at the end: `Closes #12`, `Refs #34`.
- **Breaking change:** `!` after the scope (`feat(api)!: ...`) and a `BREAKING CHANGE: ...` line in the body.
- One logical change per commit. Never commit secrets, generated noise, or unrelated formatting.

## Branches

`<type>/<short-slug>`: lower case, hyphenated, at most four words. `feat/calendar-rsvp`, `fix/token-refresh`, `chore/bump-vite`. Optionally the issue number first: `feat/42-calendar-rsvp`.

## Pull requests

- **Title:** `[TYPE] Area: summary`. TYPE is `FEAT`, `FIX`, `PERF`, `REFACTOR`, `DOCS`, or `CHORE`; the summary is lower case after the colon and under 80 characters. Example: `[FEAT] Calendar: rsvp from the invite email`.
- **Body:** the repo's PR template (`.github/pull_request_template.md`): What this does (plain language, first), Changes, How it was tested, Screenshots for UI changes, Linked issues.
- <Merge method: squash | merge | rebase.> With squash, the PR title becomes the commit on the main branch, so write it in the commit format instead: `feat(calendar): rsvp from the invite email`.

## Issues

- **Title:** `[TYPE] Area: summary`, under 80 characters. TYPE is `BUG`, `FEATURE`, `TASK` (a slice of planned work from `/create-tasks`), `SECURITY` (hardening, safe to discuss publicly), `PERFORMANCE`, `DEBT` (works, but hard or risky to change), or `DOCS`.
- **Body:** the matching template in `.github/ISSUE_TEMPLATE/`, same sections in the same order.
- **Labels:** <none, the title carries the type | the labels used, and what each means>.
- **Dependencies:** the tracker's native blocked-by link (`docs/agents/issue-tracker.md`), never only a comment.
- **Never** file an exploitable vulnerability as a public issue: <the private channel, e.g. GitHub private vulnerability reporting or an email address>.
