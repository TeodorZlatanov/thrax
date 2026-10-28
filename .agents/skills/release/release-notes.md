# Writing release notes

Release notes say what changed for the people who use or run the product, verified against the code. Commit subjects and pull request descriptions are clues, not evidence: one commit can hold several unrelated changes, and one feature can span many commits.

## Build the evidence

Resolve both ends of the range to commit SHAs, and read the code at those SHAs rather than in the working tree:

```bash
git log --reverse --no-merges --format='%H %s' "$base..$target"
git diff --find-renames --stat "$base" "$target"
git show --find-renames "$commit" -- "$path"
```

Read the patch of every commit, with the tests, migrations, config, and docs it touches, until you can say what changed and who notices. Large ranges go in groups of paths; never summarise from the first page of commits or a truncated diff. Check the final `base..target` diff so reverted, superseded, or unfinished work stays out.

Keep a table while you read:

| Change | Who notices | Before → after | Commits, pull requests, paths | In or out, and why |
|---|---|---|---|---|

Every commit lands in at least one row, even if only as "out: internal refactor, no visible change". Split a commit that did two things; merge commits that delivered one thing. A claim you can't back with code stays in the table as an open question, not in the notes.

## The format

```markdown
### <Product> <version>

<Two short sentences on the most important changes.>

Released on YYYY-MM-DD.

### Breaking changes

- [Area] What changed, who it affects, and what they must do ([#123](<pull request URL>))

### Features

- [Area] Add ... ([#124](...))

### Bug fixes

- [Area] Fix ... ; it now ... ([#125](...))
```

- Sections in this order, only those with entries: **Breaking changes**, **Features**, **Preview features** (opt-in or experimental, with how to turn them on), **Bug fixes**, **Performance** (with numbers only when measured), **Documentation**, **Contributors**.
- One bullet per outcome, starting with a verb, with an optional `[Area]` prefix from the product's areas (the scopes in `docs/agents/git-conventions.md`). Combine backend and frontend work that delivers one thing.
- For a fix, say what failed and what works now. For a breaking change, the action the reader must take, with a short example when it helps.
- Link each bullet to its pull request; with none, to the commit's short SHA. Check each link belongs to the range; never guess a number.
- Contributors: the human accounts on the included pull requests and commits, deduplicated, bots excluded, alphabetical, as `[@handle](https://github.com/handle)`. Never infer a handle from a name or an email address.
- End with `**Full Changelog**: [<base>...<target>](<repo URL>/compare/<base>...<target>)`; a first release has none.
- With images, add `### Images` after the changelog link: a table of each image and its digest, copied from the release's `images.txt` after verifying its signature (`cosign verify-blob images.txt --bundle images.txt.sigstore.json --certificate-oidc-issuer https://token.actions.githubusercontent.com --certificate-identity <the release workflow URL>@refs/tags/<tag>`), and that command for readers to run. Never fill the table from a mutable tag, and never claim a verification you didn't run.

## Keep out

Internal refactors, dependency bumps, and CI changes, unless they change something a user or operator notices (a security fix, a new minimum version). Plans, task numbers, and file paths. Undisclosed security details. Marketing language, emojis, and empty sections.

## Check before showing

Every bullet maps to a row in the table; mixed commits were split and related ones combined; the version, date, and links are right; the summary is two sentences. Report anything you couldn't verify alongside the draft.
