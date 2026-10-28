---
name: create-issue
description: File or refine an issue (bug, feature, security hardening, performance, tech debt, docs) in the project's title and template format, after checking the code so the issue points at the right places. Use when the user asks to report, file, open, draft, or track a bug, feature request, security weakness, or performance problem, or to record tech debt or a docs gap, or to rename issues to the convention. Not for splitting planned work into tasks (that is /create-tasks).
---

# Create an issue

Read `docs/agents/git-conventions.md` (title format, types, areas, labels, the private channel for vulnerabilities) and `docs/agents/issue-tracker.md` (where issues live and the commands for it).

**Exploitable vulnerabilities never go in a public issue.** If the report would let someone attack the product, stop and point the user to the private channel in the conventions file.

## 1. Check before you write

An issue that points at the wrong place costs more than no pointer. For anything beyond a one-liner:

1. Confirm the problem or the gap is real: search the code (`rg`), read the files involved, and reproduce a bug when you can. Never claim "X isn't handled" without having looked.
2. Note where the change would land, as `path/to/file:line`. If you can't verify a location, name the area ("somewhere in `src/billing/`") instead of inventing a path.
3. Check for an existing issue covering it (`gh issue list --search "<words>" --state all`). If one exists, offer to update it instead.
4. Read the rules that apply to the area (`.agents/rules/`), and the blueprint documents when the issue changes a feature, screen, stored data, or access.

If the user asks for analysis first, report what you found and wait.

## 2. Title and body

- **Title:** `[TYPE] Area: summary`, under 80 characters: `[BUG] Billing: invoice total ignores discounts`.
- **Body:** the matching form in `.github/ISSUE_TEMPLATE/`, with its sections as `##` headings in the same order. The essentials:

| Type | Sections |
|---|---|
| BUG | Summary, Steps to reproduce, Expected, Actual, Is it a regression?, How often, Severity, Area, Environment, Notes |
| FEATURE | Summary, Motivation, User story, Scope (In and Out), Acceptance criteria, Area, Data and access, Blueprint IDs, Alternatives considered, Notes |
| SECURITY | Summary, Category, Severity, Affected parts, Impact, Evidence, Suggested fix |
| PERFORMANCE | Summary, Current measurement, Who is affected and how much, Target, How to reproduce, Suspected cause |
| DEBT | Summary, What it costs, Proposed change, Done when, Area, Notes |
| DOCS | Where, What is wrong or missing, Suggested fix |

(`TASK` issues come from `/create-tasks`, in the task form's shape.)

- **Acceptance criteria** are checks someone can verify ("the total includes discounts on the PDF and the API response"), never "works correctly". Every in-scope item gets at least one, and so do the tests, docs, and migrations it needs.
- **Notes** carry the pointers from step 1: files with line numbers, constraints, related issues.
- No emojis, no em dashes, no narration ("as discussed", "per the user"), and no AI attribution (no "Generated with ..." footer).

## 3. File it

```bash
gh issue create --title "[BUG] Billing: invoice total ignores discounts" --body-file - <<'EOF'
## Summary
...
EOF
```

Then:

- **Dependencies:** link blockers with the tracker's native relationship (the commands are in `docs/agents/issue-tracker.md`), not a comment.
- **Images:** the CLI can't attach them. Tell the user to drag the image into the issue in the browser.
- **Labels and projects:** only what the conventions file says.

Give the user the issue's URL.

## Renaming to the convention

`gh issue edit <n> --title "[TYPE] Area: summary"`, one issue at a time, after showing the user the old and new titles.
