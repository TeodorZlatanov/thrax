---
name: release
description: Cut a release. Checks main is green, picks the next version from the commits, drafts the release notes, tags on the user's yes, watches the release workflow, and publishes the notes. Pass a version or "rc" to override the choice, or "notes <tag>" to only write the notes for an existing release.
disable-model-invocation: true
---

# Release

A release is a `v*` tag on a commit on main. Pushing the tag runs `.github/workflows/release.yml`, which runs the full CI again on that commit, publishes what the project ships (signed images, a package, a deploy), and creates the GitHub release. This skill decides the version, writes the notes, and cuts the tag: the workflow does the rest.

Pushing the tag publishes. Nothing is tagged or pushed without the user's explicit yes in this run.

## 1. Preconditions

Check all of these, and stop with what is missing:

- **The release workflow exists:** `.github/workflows/release.yml`, or the project's own release process (`release-please`, `changesets`, `semantic-release`, a documented manual process). With its own process, follow it to cut the version, and use this skill only for the notes (step 3). With none, offer to set one up by following [setup/SETUP.md](setup/SETUP.md), and stop after that.
- **On main, clean, and current:** `git status --porcelain` is empty, `git fetch origin --tags` has run, and `HEAD` equals `origin/main`.
- **CI passed on this exact commit:** `gh run list --workflow ci.yml --commit "$(git rev-parse HEAD)" --json status,conclusion`. Still running: wait for it (`gh run watch`). Failed: stop and point to `ci-pipeline`.

## 2. The version

- **The last release:** the highest stable tag that is an ancestor of `HEAD`: `git tag --merged HEAD --list 'v*' --sort=-v:refname | grep -v -- '-rc\.' | head -1`. Compare versions numerically, never by tag date. No tag: this is the first release; propose `v0.1.0`.
- **The commits since:** `git log --no-merges --format='%h %s%n%b' <last>..HEAD`. Nothing since the last tag: say so and stop.
- **The bump**, from the commit types in `docs/agents/git-conventions.md`:
  - a breaking change (`type!:` or a `BREAKING CHANGE:` footer): major, or minor while the version is `0.x`;
  - otherwise any `feat`: minor;
  - otherwise any `fix` or `perf`: patch;
  - only `chore`, `ci`, `docs`, `test`, `refactor`, `build`: ask whether a release is worth cutting at all.
  
  Read the code behind a commit whose subject undersells it: a `refactor` that changes an API is breaking whatever its type says.
- **A release candidate** (`rc`, or the user wants to try it first): `vX.Y.Z-rc.N`, with N one more than the highest existing `-rc` for that version. A candidate is published as a pre-release and never moves `latest`.
- A version passed to the skill wins, but say so if the commits suggest a bigger bump.

## 3. The notes

Draft the notes before tagging, from the code, by following [release-notes.md](release-notes.md). Save the draft to `.scratch/releases/<tag>.md`.

## 4. Confirm, then tag

Show the user, in one message:

- the version and why (the breaking changes, features, and fixes that set it),
- the range (`<last>..<sha>`, with the commit count),
- the draft notes,
- what the push will set off (the jobs in `release.yml`: CI, images, packages, deploys).

On an explicit yes:

```bash
git tag -a "<tag>" -m "<tag>" && git push origin "<tag>"
```

Never move, delete, or re-push an existing tag.

## 5. Watch the release

Find the run (`gh run list --workflow release.yml -L 1`) and watch it (`gh run watch <id> --exit-status`). Report each job as it finishes; a deploy that waits for an environment approval is waiting for the user, so say where to approve it.

If the run fails, read `gh run view <id> --log-failed` and report what failed and why. Don't retry the tag. The fix goes to main through the normal flow, then a new version (the next patch, or the next `-rc`). Deleting a failed tag is the user's call, and only when nothing was published under it.

## 6. Publish the notes

Once the GitHub release exists, re-read its body (`gh release view <tag> --json body`). If someone edited it since the workflow created it, merge their changes into the draft. Then:

```bash
gh release edit "<tag>" --notes-file ".scratch/releases/<tag>.md"
```

Read the body back to confirm, and give the user the release URL.

**Notes only** (`notes <tag>`): skip steps 1, 2, 4, and 5; the range is that tag and the stable release before it.
