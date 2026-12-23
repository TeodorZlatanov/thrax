# Commands

The exact commands for working in this repo. Skills read this instead of guessing: `build-task` and `test-first` for typecheck and single test runs, `code-review` and `lessons-learned` for the check that should already exist, `debug` for a fast loop.

**Toolbox:** `./manage.py`

When the toolbox isn't `none`, every command below runs through it, and installing on the host is refused.

| Job | Command | Notes |
|---|---|---|
| Install dependencies | `./manage.py uv sync` and `./manage.py pnpm install` | `./manage.py up` also installs from the lockfiles first |
| Add a package | `./manage.py uv add <name>`, `./manage.py run sh -c 'cd src/web && pnpm add <name>'` | Five-day minimum enforced by `pyproject.toml` and `pnpm-workspace.yaml` |
| Run the app locally | `./manage.py up` | Serves `http://localhost:8080` (Caddy: `/api/sim/*`, `/api/fd/*`, `/api/stations/*`, `/api/ops/*`, `/yamcs/*` for Yamcs's web interface and API, the rest to Vite). Logs: `./manage.py logs [service]`. Stop: `./manage.py down` |
| Lint | `./manage.py run ruff check` and `./manage.py pnpm --filter thrax-web lint` | |
| Format | `./manage.py format` | ruff for Python, oxfmt for the web app |
| Typecheck | `./manage.py run ty check` and `./manage.py pnpm --filter thrax-web typecheck` | |
| Import contracts | `./manage.py run lint-imports` | The service boundaries from `pyproject.toml` |
| Test, everything | `./manage.py run pytest -q -n auto` and `./manage.py pnpm --filter thrax-web test` | About 80 seconds and 10 seconds on 10 cores. `-n auto` runs one pytest process per core; without it the Python tests take over 4 minutes. Every toolbox command starts PostgreSQL first: the `ops` tests use its `thrax_test` database, or `thrax_test_gw0` and so on, one per process, under `-n`. Each is emptied before each test, so don't run the suite twice at once |
| Test against the real Yamcs | `./manage.py test-yamcs` | Needs the stack up. Runs in Yamcs's own network namespace (the `yamcs-tests` service). Sends encoded Frames to Yamcs's `thrax-test` instance and reads them back from it, and sends Commands through it and catches their TC Frames on `localhost:10019`, so the app's `thrax` instance never sees either. `./manage.py check` leaves these out |
| Test the Yamcs extensions | `./manage.py test-yamcs-java` | Maven runs the JUnit tests of Thrax's Java in `src/yamcs/src/` (from milestone 8, the CatSat preprocessor), in the Yamcs image. `./manage.py check` leaves them out |
| Test, one file | `./manage.py run pytest src/thrax/sim/tests/test_clock.py` or `./manage.py run sh -c 'cd src/web && pnpm exec vitest run src/clock/formatSimClock.test.ts'` | |
| Build | `./manage.py pnpm --filter thrax-web build` | The Python services run from source |
| Database schema (the ops service) | `./manage.py run alembic upgrade head`, `./manage.py run alembic revision -m "…"` | Alembic migrations in `src/thrax/ops/migrations/versions/`. The `ops` service upgrades to head itself at start. Alembic reads the database from `THRAX_DATABASE_URL`. The `accounts` service has its own migrations and database, and creates and upgrades it at start too |
| Choose a new password for an account | `./manage.py password-link <username>` | Prints a link that works once, for 7 days. Needs the stack up |
| Give an account its roles | `./manage.py set-roles <username> [operator] [instructor]` | Exactly the ones named; none leaves a Viewer. Holds from the person's next request |
| See which role may do what | `./manage.py run pytest -s src/thrax/tests -k who_may_do_what` | Every change of every service, by role, from `src/thrax/accounts/rules.py` |
| Full check (what CI and the pre-commit hook run) | `./manage.py check` | Format check, lint, typecheck, import contracts and tests for Python and web, in one container |
| Check the CI workflows (actionlint, zizmor) | `docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:1.7.12@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667 && docker run --rm -v "$PWD:/repo:ro" -w /repo ghcr.io/zizmorcore/zizmor:1.31.1@sha256:42d409dbb851d4c5d35a058cf042b828bea1e3f2884378c526eb0974780e18d9 --offline .github` | Before pushing a change to `.github/` |
| Production images: build, then lint, test, scan | none | Thrax runs only locally |
| Deploy, and roll back | none | Local only |

## UDP ports inside the Docker network

Frames travel between the services over UDP, one Frame per datagram. None of these ports is published to the host.

| Port | Listener | What arrives |
|---|---|---|
| 10015 | Yamcs, `thrax` instance | TM Frames the Prime station decoded, from the Ground Station Emulator |
| 10016 | Ground Station Emulator | Every TM Frame BALKAN-2-SIM sends, from the Simulator. Every other spacecraft has ten ports of its own from 11010 (`Ports` in `src/thrax/fleet/registry.py`) |
| 10017 | Yamcs, `thrax-test` instance | TM Frames from `./manage.py test-yamcs` |
| 10018 | Ground Station Emulator | TC Frames from Yamcs's `thrax` instance |
| 10019 | `./manage.py test-yamcs`, at `localhost` in Yamcs's network namespace | TC Frames from Yamcs's `thrax-test` instance |
| 10020 | Simulator | TC Frames the uplink station got through, for the Onboard Software |
| 10030 | Yamcs, `thrax` instance | S-band Frames the Prime S-band station decoded: CFDP PDUs of a File Downlink |
| 10031 | Yamcs, `thrax-test` instance | S-band Frames from `./manage.py test-yamcs` |
| 10032 | Yamcs, `thrax-scenario-test` instance | S-band Frames from `./manage.py test-yamcs` |
| 10033 | Yamcs, `thrax-scenario` instance | S-band Frames from the Scenario's Ground Station Emulator |
| 10034 | Ground Station Emulator, both | Every S-band Frame BALKAN-2-SIM sends, from the Simulator |
| none | Yamcs, `thrax-replay-esa` and `thrax-replay-esa-test` instances | No link: the `replay` service sets an ESA week's values through Yamcs's API |
| 10040 | Yamcs, `thrax-replay` instance | An opened CatSat stretch's Frames, from the `replay` service, each behind 8 octets of its SatNOGS reception time |
| 10041 | Yamcs, `thrax-replay-test` instance | CatSat Frames from `./manage.py test-yamcs` |

## Gotchas

- Run `./manage.py hooks` once per clone, so git uses the hooks in `.githooks/`.
- The editor's dev container is the `toolbox` service (`.devcontainer.json`). `./manage.py` commands work the same from the host or inside it.
- `.venv`, `node_modules` and `.cache` are Docker volumes, so they look empty on the host. An editor outside the dev container can't see the installed packages. `docker compose --profile dev down -v` deletes them (and the clock, the pass log, the Logbook's database and the orbit data); `./manage.py up` reinstalls.
- Yamcs's first start downloads it from Maven Central and takes a few minutes; `docker compose logs -f yamcs` shows the progress. Later starts take seconds, from the `maven-cache` volume. Its archive is the `yamcs-data` volume, one store per instance: `thrax` for the app, `thrax-test` for `./manage.py test-yamcs`. Yamcs reads its config only at start, so run `docker compose restart yamcs` after changing `src/yamcs`. It also looks up the Ground Station Emulator's address only at start, to send it Commands, so it starts after `stations` and compose restarts it whenever it restarts `stations`.
- Yamcs's versions (in `src/yamcs/pom.xml` and `yamcs.Dockerfile`) aren't covered by the package managers' five-day rule. Check a release's date by hand before bumping one.
- `ops` asks Open-Meteo's archive API for each Image's cloud cover, at `THRAX_OPEN_METEO_URL` in `compose.yaml`. To see "Cloud cover unknown", point it at an address nothing answers: `THRAX_OPEN_METEO_URL=http://127.0.0.1:9 docker compose up -d ops`, and `docker compose up -d ops` again to undo it. It asks only for hours already over by the wall clock, and backs off 5 minutes after a failure.
- `ops` finds each downlinked Image's Sentinel-2 View through Earth Search, at `THRAX_EARTH_SEARCH_URL` in `compose.yaml`, and reads the scene from Element 84's bucket on AWS. A footprint in one tile takes 30 to 60 MB, and one across tiles up to 110 MB. It fetches one View a minute and waits 5 minutes after a failure. To see "Sentinel-2 View not fetched yet", point it at an address nothing answers: `THRAX_EARTH_SEARCH_URL=http://127.0.0.1:9 docker compose up -d ops`, and `docker compose up -d ops` again to undo it. An Image that has its View keeps it.
- `ops` fetches the ground under the imager from NASA GIBS, at `THRAX_GIBS_URL` in `compose.yaml`: a tile of about 16 KB the first time someone looks at it on S18, kept in the `ground-pictures` volume. It waits 5 minutes after a failure. To see "No ground picture here", point it at an address nothing answers: `THRAX_GIBS_URL=http://127.0.0.1:9 docker compose --profile dev up -d --no-deps ops`, and the same without the variable to undo it. Ground seen before still shows.
- Replay (from milestone 8) fetches CatSat's Frames from SatNOGS DB with your own free token. Register at db.satnogs.org, copy the API token from your account's page, and add `THRAX_SATNOGS_TOKEN=<token>` to `.env` at the repo's root (it is gitignored, never committed). Then `docker compose --profile dev up -d replay` picks it up. Without it, S16 says so and Fetch stays disabled.
- Replay's ESA weeks (from milestone 8) read ESA-ADB Mission 2, which you download once by hand: `ESA-Mission2.zip`, 4.1 GB, from Zenodo record 12528696 (https://zenodo.org/records/12528696), CC BY 3.0 IGO. Put the zip in `data/esa-adb/` at the repo's root (gitignored) and unzip it there, so `data/esa-adb/ESA-Mission2/channels/` sits beside `data/esa-adb/ESA-Mission2.zip`. Then `docker compose --profile dev restart replay`. The first check hashes the zip against Zenodo's MD5 and reads every channel, which takes minutes; S16 says "Checking" until it is done.
- Never run `uv`, `pnpm` or `npm` on the host. The package guard refuses it; go through `./manage.py`.
