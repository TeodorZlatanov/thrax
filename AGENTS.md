# Thrax

Thrax is a training-grade mission control platform. Thrax Orbital (fictional) uses it to fly a fleet of simulated imaging CubeSats, each on a real satellite's orbit: BALKAN-2-SIM, a 6U on the orbit of EnduroSat's BALKAN-2 (NORAD 69024), BALKAN-1-SIM, a 16U, and any added on screen. The orbits, the ground stations and the cloud cover over imaging targets are real; everything onboard is simulated. Each formula is built test-first against a library reference where one exists, and checked against an independent hand calculation that becomes a test case.

## Read first

- `GLOSSARY.md`: the project's language. Use its terms; avoid the ones it lists under _Avoid_.
- `docs/adr/`: decisions that are hard to reverse (the hybrid Simulator, Yamcs as the core, the canvas globe, one Yamcs instance per spacecraft).
- `docs/blueprint/` (local only, not in git): what is being built now and in what order.

## Layout

- `src/thrax/`: one Python package, one process per service (`python -m thrax.<service>`).
  - `astro`: shared orbit and physics maths
  - `element_sets`, `ground_stations` and `spacecraft_model`: shared data, the stored element sets (only Flight Dynamics writes them), the station catalogue and the spacecraft model figures
  - `pointing`: shared, the law that says where each ADCS mode points and which body axes carry the arrays and the imager, with the vector and quaternion helpers. The Onboard Software reads it, so it depends on no service and not on `astro`
  - `fleet`: shared, which spacecraft fly (`fleet.json` in the `orbit-data` volume, written only by Flight Dynamics) and `fleet_app`, which hosts one app per spacecraft at `/<NORAD number>/` in `sim`, `flight_dynamics` and `stations` (ADR 0005). A service's app for one spacecraft knows nothing of the others; the Scenario services run it bare, without the number
  - `sim`: the Simulator, which owns the true position and the Sim Clock, and runs the Onboard Software (`sim.onboard`), kept from the physics by an import rule; from milestone 7 the Onboard Software holds the imager and its Payload Store, and the ADCS's TARGET mode
  - `flight_dynamics`: pass and eclipse prediction; from milestone 7 it reads the Areas of Interest and predicts their Imaging Opportunities; from milestone 12 it works out the Expected attitudes the 3D view draws, by the pointing law of `pointing`
  - `stations`: the Ground Station Emulator, which forwards the Frames a station can hear to Yamcs, and shares each station between the spacecraft, one at a time (`allocation.py`)
  - a Scenario run (from milestone 6) flies on a second set of the same three services, `scenario-sim`, `scenario-fd` and `scenario-stations` (`THRAX_SCENARIO=1`), and Yamcs's `thrax-scenario` instance; `ops` drives them through their `/instructor/` endpoints, which Caddy never routes. `scenario-sim` doesn't reload on a code change, since that would lose the run: restart it by hand
  - `replay` (from milestone 8): fetches CatSat's Frames from SatNOGS DB with the operator's token (`THRAX_SATNOGS_TOKEN` in `.env`), keeps each stretch in its own volume, and feeds an opened one to Yamcs's `thrax-replay` instance, where a replay processor (`replay`, of type `replay-archive`) plays it from the playhead S16 moves; the instance decodes CatSat's CSP beacons through `catsat.xml` and a Java preprocessor in `src/yamcs/src/main/java/`. It sends no Command
  - `links`: shared, the UDP link Frames travel on
  - `postgres`: shared, how a service creates and opens its database and upgrades its schema with Alembic
  - `accounts` (from milestone 17): who may use Thrax and who is signed in, in a database of its own (`thrax_accounts`), and the gate: Caddy asks its `/check` about every request before passing it on to a service or to Yamcs (ADR 0007). `rules.py` is the one table of which role may do what: a new endpoint that changes something is refused until it has a rule there, and `src/thrax/tests/` fails until then. No other service checks a session or a role; they get both in `X-Thrax-Account` and `X-Thrax-Role`, which only Caddy sets
  - `ops`: the Logbook, the Procedure runs, the Anomalies and the signed handovers (from milestone 5), in PostgreSQL, its schema migrated by Alembic; it reads the Procedure files at start, checked against the spacecraft database, and posts the Yamcs events that raise alarms Yamcs can't raise itself; from milestone 6 it runs Scenarios, keeps every record by mission (`live` or a run's id), and measures and keeps each run's debrief; from milestone 7 it keeps each mission's Image catalogue, from the capture reports and file lists Yamcs decodes, with each Image's quality and its real cloud cover, which it asks Open-Meteo for (`THRAX_OPEN_METEO_URL`) and caches, and its Imaging Plans; from milestone 9 it keeps each downlinked Image's Sentinel-2 View, a real scene it finds through Earth Search (`THRAX_EARTH_SEARCH_URL`) and cuts to the footprint with rasterio; from milestone 12 it keeps NASA's pictures of the ground under the imager (`THRAX_GIBS_URL`), each tile fetched the first time someone looks at it; from milestone 13 it flies the Automatic Passes (`automatic_passes.py`): PING and DUMP at each Pass of a Live spacecraft whose switch is on, the only Commands it sends by itself; from milestone 16 it proposes the Pass plan (`pass_plan.py`): who gets each station in the Station conflicts of the next 24 hours, by points; once the Operator approves it, the Ground Station Emulator follows it as Station choices; from milestone 17 it also does in Yamcs what the Operator asks for, Commands, the next-pass queue and alarms, because the browser may only read Yamcs
- Services never import each other (`lint-imports` enforces it); they talk over HTTP and UDP.
- `src/web/`: the operator UI (React, TypeScript, Vite; the globe is d3-geo on a canvas, as in the mock, ADR 0004). `session/` is the sign-in page and the session: every request to a service goes through its `askThrax`, never `fetch`. Whatever changes something stands in an `OnlyFor` its role, with one `RoleReason` for the screen or the card. `spacecraftView/` is the 3D view of the spacecraft, on Commanding and on the Attitude screen (`attitude/`): Three.js, in `scene/`, loaded only with the view (ADR 0006). `decidePicture.ts` decides what it shows, with no drawing in it.
- `operations/`: flight Procedures, one YAML file each in `operations/procedures/` (`ops` reads them at start, so restart it after a change), Scenarios in `operations/scenarios/` with their recorded element sets, read the same way, Areas of Interest in `operations/targets/` (Flight Dynamics reads them at start, so restart `flight_dynamics` and `scenario-fd` after a change), and operator Scripts (later milestones).

## Agent skills

Installed from agent-kit into `.agents/skills/` (`.claude/skills` links to it). The user runs `/skill-guide` to choose a skill.

- **Commands**: how to install, run, lint, typecheck, and test. See `docs/agents/commands.md`.
- **Conventions**: before editing a file, read every rule in `.agents/rules/` whose `paths:` match it (Claude Code loads them itself). New and changed code follows them; untouched code is cleaned up only in its own commit. Commits, pull requests, and issues follow `docs/agents/git-conventions.md`, through the `commit`, `/open-pr`, and `create-issue` skills.
- **Packages**: no version younger than five days is installed; the package managers enforce it from the project's config. Package commands, the app, and its tests run in Docker through `./manage.py`, never on the host (`docker-dev`). The editor's dev container is the same toolbox (`.devcontainer.json`).
- **Issue tracker**: GitHub issues on TeodorZlatanov/thrax (run `gh` as TeodorZlatanov). See `docs/agents/issue-tracker.md`.
- **Domain docs**: single context. See `docs/agents/domain.md`.
- **Design**: UI work follows the signed-off `docs/blueprint/design-brief.md`; `code-review` adds an Interface axis (`ui-review`) when a diff touches UI.
- **Browser testing**: two Playwright MCP browsers in Docker test the running app (`ui-browser-test`). See `docs/agents/browser-testing.md`.
- **CI and releases**: `.github/workflows/ci.yml` runs on every push to `main` and every pull request: the steps of `./manage.py check`, the tests against the real Yamcs, the Java tests, a secrets scan, and a lint of the workflows. Change it through the `ci-pipeline` skill. The pre-commit hook runs `./manage.py check` on every commit. Nothing is released or deployed.
- **Token use**: start each task in a fresh session (`/clear`); between phases prefer `/handoff` and a fresh session to compacting one long session again. Search code with `rg`, or `ast-grep` for code shapes (a call, a function signature), and read the lines you need, not whole files.
- **Blueprint**: whole product, one milestone at a time; local only; signed off with a date, no name. Work that adds or changes features, screens, stored data, roles, or integrations needs a 6/6 `check-blueprint` before it is broken into tasks or built. See `docs/agents/blueprint.md`.

## Compact instructions

When compacting, keep: the task and its acceptance criteria, decisions made and why, files changed or about to change (paths), commands that failed and how they were fixed, and open questions. Drop: full file contents and command output that can be re-read, and exploration that led nowhere.
