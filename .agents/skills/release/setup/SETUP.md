# Setting up releases

`/setup-project` follows this when the project ships versions (a deployed app, a library, images), and `/release` follows it the first time it finds no release workflow. The result: pushing a `v*` tag cut from main runs the full CI on that commit, publishes what the project ships, and creates a GitHub release. GitHub only. Propose the change as one list, write what the user accepts, then prove it.

## 0. Explore

- An existing release process: a release workflow, `release-please`, `changesets`, `semantic-release`, a `CHANGELOG.md`, tags in `git tag --list`. **A working process stays.** `/release` then follows it (cut the version its way, and only write the notes), and this file adds nothing.
- What the project ships: container images (`.docker/prod/images.conf`, from `container-images`), a package (npm, PyPI), a static site, or a deploy to a platform named in `tech.md`.
- The CI workflow: `.github/workflows/ci.yml` must have the `workflow_call` trigger, so the release can run it.

## 1. The workflow

Copy [release.yml](release.yml) to `.github/workflows/release.yml`, then fit it:

- **Images:** the `images` job reads `.docker/prod/images.conf`, so it needs no changes. For arm64 as well, add `docker/setup-qemu-action` (pinned) and set `--platform linux/amd64,linux/arm64` on the push only; the checks keep running on the amd64 build.
- **No images:** delete the `images` job, set the `release` job's `needs` to `[verify, checks]`, and delete its download, cosign, and `images.txt` steps and arguments.
- **A package:** add a `publish` job after `checks` using the registry's trusted publishing (OIDC: `id-token: write`, no token secret), with provenance (`npm publish --provenance`, or PyPI's trusted publisher with `pypa/gh-action-pypi-publish`, pinned).
- **A deploy:** see section 2.

Lint the result with the workflows check from `docs/agents/commands.md`.

## 2. Deploying

Deployment depends on the platform `tech.md` names, so write it with the user rather than from a template. Hold it to these rules:

- A `deploy` job after `release` (or after `checks` when nothing is published), running in a GitHub **environment** (`environment: production`) with required reviewers, so a person approves each production deploy. Pre-releases (`-rc.N`) deploy to `staging` instead, when there is one.
- It authenticates with OIDC (`id-token: write`) to the cloud or platform, never with a long-lived key in a secret. Where only a token is possible, it is an environment secret, scoped to that environment.
- It deploys the image **by digest** from `images.txt`, never by a mutable tag like `latest`.
- It ends with a smoke check against the deployed URL (the health endpoint answers, and the version it reports is the tag); a failed check fails the job.
- Rolling back is deploying the previous release's digest. Write that command into `docs/agents/commands.md` next to the deploy.
- Migrations that can't be undone run as their own step before the new version takes traffic, and only after the user has agreed how they would be reversed.

## 3. Prove it

1. The workflows check passes on the new file.
2. Ask before cutting anything. On yes, cut a first pre-release with `/release` (`v0.1.0-rc.1`), watch the run, and show the GitHub release and, with images, `cosign verify` passing for one image:

   ```bash
   cosign verify <image>@<digest> \
     --certificate-oidc-issuer https://token.actions.githubusercontent.com \
     --certificate-identity "https://github.com/<owner>/<repo>/.github/workflows/release.yml@refs/tags/<tag>"
   ```

3. Tell the user that a pre-release never moves `latest`, and that a failed release is fixed forward with the next version, not by moving the tag.
