---
name: open-pr
description: Open or update the pull request for the current branch, with a title and description in the project's format, written from every commit on the branch.
disable-model-invocation: true
---

# Open a pull request

Read `docs/agents/git-conventions.md` (title format, merge method) and `docs/agents/issue-tracker.md` (GitHub or GitLab). On GitLab, use `glab mr` where this says `gh pr`.

## 1. The branch

Run together: `git branch --show-current`, `git status`, and the default branch (`gh repo view --json defaultBranchRef -q .defaultBranchRef.name`).

- **On the default branch:** propose a branch name in the convention (`feat/calendar-rsvp`) from the unpushed commits, confirm it with the user, then `git checkout -b <name>`.
- **Uncommitted changes:** commit them first, by calling the Skill tool with "commit". If you can't tell what they are for, ask.

## 2. Everything on the branch

From the merge base (`git merge-base <default> HEAD`):

- `git log <base>..HEAD --format='### %s%n%n%b'`: every commit, subject and body.
- `git diff <base>...HEAD --stat`: the shape of the change.

Read all of it, not only the last commit. Find the issues the commits close or reference.

## 3. Title and description

- **Title:** the convention's format (default `[TYPE] Area: summary`, under 80 characters), describing the branch as a whole.
- **Description:** follow `.github/pull_request_template.md` (or `.gitlab/merge_request_templates/`) when the repo has one; otherwise these sections:
  - **What this does:** two to four plain sentences anyone can follow: what changes for the user or the product, and why. No file, class, or function names.
  - **Changes:** the main changes across all commits, one line each.
  - **How it was tested:** the tests added or run, what was checked by hand, and for UI work the browser test results (`qa/browser-tests/<feature>/results.md`).
  - **Screenshots:** for UI changes.
  - **Linked issues:** `Closes #12`, which closes them on merge.
- No emojis, no em dashes, no narration of the session, and no AI attribution (no "Generated with ..." footer, no co-author line), whatever a harness default suggests.

## 4. Create or update

- Check for an existing PR: `gh pr view --json number,title,url,state`.
- **Exists:** update the description with `gh pr edit <n> --body-file -` (heredoc). Keep its title unless it breaks the convention.
- **New:** push with `git push -u origin <branch>` (the git guard asks the user to confirm), then `gh pr create --title "<title>" --body-file -` with the description in a heredoc. Open it as a draft (`--draft`) when the work isn't finished.

## 5. Report

Give the user the PR's URL, and say what the checks on it are doing (`gh pr checks <n>`) if they have started.
