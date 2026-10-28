# Setting up production images

`/setup-project` follows this when the project ships as container images (the signed-off `tech.md` says so, or the repo already has production Dockerfiles). Propose the change as one list, write what the user accepts, then prove it.

## 0. Explore

- Existing production Dockerfiles, and how they are built and published today. **A working build stays:** read it against the [rules](../SKILL.md#writing-a-dockerfile) and propose only what it lacks (a pinned base, a non-root user, a second stage, the checks), one item at a time.
- What each image runs (its command, port, and the files it needs), from the code and `compose.yaml`.
- The registry: GitHub Container Registry (`ghcr.io/<owner>/<repo>-<name>`) unless the project uses another.

## 1. Files

| From | To |
|---|---|
| [images.sh](images.sh) | `.docker/prod/images.sh`, executable |
| [images.conf](images.conf) | `.docker/prod/images.conf`, one line per image |
| [hadolint.yaml](hadolint.yaml) | `.docker/prod/hadolint.yaml` |
| [trivyignore](trivyignore) | `.docker/prod/trivyignore` |
| [structure-test.yaml](structure-test.yaml) | `.docker/prod/tests/<name>.yaml`, one per image, filled in from what the image runs |
| [node.Dockerfile](node.Dockerfile) or [python.Dockerfile](python.Dockerfile) | `.docker/prod/<name>.Dockerfile`, for a new image, adapted to the app |

Then:

- `.dockerignore` at the root: `.git`, `.env*`, `node_modules`, `.venv`, `.cache`, `reports`, `qa`.
- `reports/` in `.gitignore`.
- Rows in `docs/agents/commands.md` for building and checking images.

## 2. In CI

With the `ci-pipeline` workflow in place, add one job to `.github/workflows/ci.yml` and add it to `all-green`'s `needs`:

```yaml
  images:
    needs: [node, python]
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1
      - name: Build
        run: .docker/prod/images.sh build
      - name: Lint
        run: .docker/prod/images.sh lint
      - name: Structure tests
        run: .docker/prod/images.sh test
      - name: Vulnerability scan
        run: .docker/prod/images.sh scan
```

Set `needs` to the stack jobs, so images are only built once the code passes.

## 3. Prove it

1. `images.sh build`, then `lint`, `test`, and `scan` all pass for every image. A scan that fails on a fresh setup is a finding to fix (usually a base bump or removing the package manager), not to ignore.
2. Each image runs read-only with no capabilities: `docker run --rm --read-only --cap-drop ALL --tmpfs /tmp <image>:ci` starts, and its health endpoint or command answers.
3. Break a spec on purpose (expect `user: "0"`), run `images.sh test`, see it fail, and restore it.
