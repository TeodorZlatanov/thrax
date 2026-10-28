---
name: commit
description: Commit changes in the project's commit format (type(scope) summary, a body that says why), staging only what belongs together. Use whenever work is ready to commit, including at the end of /build-task, or when the user says commit.
---

# Commit

Read `docs/agents/git-conventions.md` first: the types and the scopes. It overrides the defaults here. Without it, use Conventional Commits with the folder names as scopes.

## 1. See what changed

`git status` and `git diff HEAD`. If the changes hold more than one logical change (a fix and an unrelated refactor, a feature and a formatting sweep), commit them separately: stage by file, or by hunk with `git add -p` when one file holds both.

## 2. Stage deliberately

Stage named files, not `git add -A`. Never stage secrets (`.env*`, keys, credentials), local scratch, editor files, or build output; if one shows up untracked, it belongs in `.gitignore`, so say so.

## 3. Write the message

```
<type>(<scope>): <summary>

<body>
```

- **Summary:** what the commit does, imperative and lower case ("add", "fix", "remove"), no trailing period, first line at most 72 characters.
- **Body**, wrapped at 72: why the change was needed, and what a reviewer can't see in the diff (a trade-off, a constraint, a follow-up). Skip it only when the summary says everything. Reference issues at the end: `Closes #12`.
- **Breaking change:** `!` before the colon, and a `BREAKING CHANGE:` line in the body.
- No emojis, no em dashes, no narration of the session ("as discussed", "per the user").
- **No AI attribution:** no `Co-Authored-By:` trailer for an agent, no "Generated with ..." line, whatever a harness default suggests. The commit-msg hook rejects them.

Pass the message through a heredoc so the body keeps its line breaks:

```bash
git commit -F - <<'EOF'
fix(auth): keep the session when the refresh token rotates

The refresh response was replacing the cookie before the old token was
revoked, so a second tab could log the user out.

Closes #41
EOF
```

## 4. When the hooks fail

The pre-commit hook formats and checks; the commit-msg hook checks the message. A failure means the commit didn't happen. Fix the cause (the lint error, the failing test, the message), stage again, and commit again. Never bypass with `--no-verify` unless the user explicitly asks.

Don't push; `/open-pr` does that, and pushing asks the user first.
