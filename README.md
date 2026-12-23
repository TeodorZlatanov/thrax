<p align="center"><img src="docs/images/orbit-tracking.jpg" width="900" alt="Orbit Tracking during a pass over Svalbard: BALKAN-1-SIM over the globe, the rest of the fleet on their own orbits in their own colours, and the next 24 hours of passes for every spacecraft"></p>

<p align="center">
  <a href="https://github.com/TeodorZlatanov/thrax/actions/workflows/ci.yml" title="CI"><img src="https://github.com/TeodorZlatanov/thrax/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://www.docker.com/" title="Docker"><img src="https://img.shields.io/badge/runs%20on-Docker-2496ED" alt="Docker"></a>
  <a href="https://www.python.org/" title="Python 3.14"><img src="https://img.shields.io/badge/python-3.14-blue" alt="Python 3.14"></a>
  <a href="https://fastapi.tiangolo.com/" title="FastAPI"><img src="https://img.shields.io/badge/FastAPI-7%20services-009688" alt="FastAPI"></a>
  <a href="https://yamcs.org/" title="Yamcs 5.13"><img src="https://img.shields.io/badge/Yamcs-5.13-1F4E79" alt="Yamcs 5.13"></a>
  <a href="https://www.postgresql.org/" title="PostgreSQL 18"><img src="https://img.shields.io/badge/postgres-18-4169E1" alt="PostgreSQL 18"></a>
  <a href="https://react.dev/" title="React 19"><img src="https://img.shields.io/badge/React-19-61DAFB" alt="React 19"></a>
  <a href="https://www.typescriptlang.org/" title="TypeScript 7"><img src="https://img.shields.io/badge/TypeScript-7-3178C6" alt="TypeScript 7"></a>
  <a href="https://rhodesmill.org/skyfield/" title="Skyfield and SGP4"><img src="https://img.shields.io/badge/orbits-Skyfield%20%2B%20SGP4-6B4FBB" alt="Skyfield and SGP4"></a>
  <a href="https://github.com/astral-sh/ruff" title="Ruff"><img src="https://img.shields.io/badge/code%20style-ruff-1ABC9C.svg" alt="Ruff"></a>
  <a href="https://github.com/astral-sh/ty" title="ty"><img src="https://img.shields.io/badge/types-ty%20%2B%20tsc-2A6DB2" alt="ty and tsc"></a>
  <a href="LICENSE" title="MIT License"><img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT"></a>
</p>

# Thrax

A mission control platform for small imaging satellites. Thrax flies a fleet: **BALKAN-2-SIM**, a
simulated 6U CubeSat, and **BALKAN-1-SIM**, a 16U, each on the **real orbit of its satellite**
(NORAD 69024 and 62611), fetched from CelesTrak every two hours. More are added on screen by their
NORAD number, up to eight at a time, as a 3U, 6U, 8U or 16U. The orbits, the ground stations, the
cloud cover over imaging targets and the scenes of the ground they show are real. Everything on
board is simulated: power, thermal, attitude control, the imager, the onboard store and the radio.

Thrax models the ground segment in software. Flight Dynamics predicts Passes and eclipses from the
element sets. The Simulator flies the spacecraft and sends CCSDS Telemetry Frames over UDP. A Ground
Station Emulator passes them on only while a station can see the spacecraft, and Yamcs decodes them,
checks limits, raises alarms and archives them, each spacecraft in an instance of its own. A station
serves one spacecraft at a time, so when two want it at once the Operator decides who gets it.
Commands take the same path back. An operations service keeps Procedures, the Logbook, Anomalies and
shift handovers in PostgreSQL.

Two more modes sit beside the live mission. **Scenarios** are training runs on a separate copy of
the spacecraft that inject faults (a degrading battery cell, a seized reaction wheel, a silent
pass) and are debriefed afterwards. **Replay** plays back real recorded data: CatSat's radio Frames
from SatNOGS, and a week of ESA's anomaly benchmark dataset to mark up and score.

## Table of Contents

- [What is real and what is simulated](#what-is-real-and-what-is-simulated)
- [Top level architecture](#top-level-architecture)
- [One Pass, end to end](#one-pass-end-to-end)
- [Several spacecraft](#several-spacecraft)
- [The services](#the-services)
- [How the work is checked](#how-the-work-is-checked)
- [Built with AI coding agents](#built-with-ai-coding-agents)
- [Requirements and quick start](#requirements-and-quick-start)
- [Everyday commands](#everyday-commands)
- [Repository layout](#repository-layout)
- [Supply chain guards](#supply-chain-guards)
- [Road to prod](#road-to-prod)
- [Data sources](#data-sources)
- [License](#license)

## What is real and what is simulated

| Data | Source | Freshness |
|---|---|---|
| Orbit of every spacecraft | CelesTrak element sets of BALKAN-2, BALKAN-1 and any satellite added | Live, refreshed every 2 hours |
| Spacecraft figures (3U, 6U, 8U and 16U) | EnduroSat's and other makers' datasheets, each with its source; the rest marked "Thrax assumption" | Fixed, in `src/thrax/spacecraft_model/` |
| Ground stations | Real sites: Plana, Svalbard, Punta Arenas, Hartebeesthoek, Dubbo, a SatNOGS station | Fixed catalogue |
| Cloud cover over imaging targets | Open-Meteo archive API | Live, cached |
| Ground under the imager | NASA GIBS, Blue Marble, 500 m a pixel | Cloud-free and years old, kept a tile at a time |
| Sentinel-2 View of each downlinked Image | Copernicus Sentinel-2, through Element 84's Earth Search | The latest clear scene before the Image, kept |
| Telemetry, Commands, Images | The Simulator | Live, simulated |
| CatSat Frames | SatNOGS DB | Recorded, fetched on demand |
| ESA anomaly weeks | ESA-ADB Mission 2 | Historical dataset |
| Scenario orbits | Recorded element sets in `operations/scenarios/` | Fixed per Scenario |

## Top level architecture

Every service is its own process with its own HTTP API. Services never import each other's code:
`import-linter` enforces it on every check. The spacecraft link is UDP, as a radio link would be.

```mermaid
flowchart TD
    UI["Web UI<br/>React 19 · d3-geo canvas globe<br/>Three.js spacecraft view"] --> Caddy["Caddy reverse proxy<br/>localhost:8080"]

    subgraph services["Ground services · FastAPI"]
        direction LR
        FD["flight_dynamics<br/>fleet · passes · eclipses<br/>imaging opportunities"]
        Ops["ops<br/>logbook · procedures · anomalies<br/>handovers · scenarios · images"]
        Replay["replay<br/>CatSat · ESA weeks"]
        Accounts["accounts<br/>who may use Thrax"]
    end

    subgraph link["Space link · CCSDS Frames over UDP"]
        Yamcs["Yamcs<br/>decoding · alarms<br/>archive · commands"] <-->|"only while in view"| Stations["stations<br/>Ground Station Emulator"]
        Stations <-->|"TM and TC Frames"| Sim["sim<br/>physics · Onboard Software"]
    end

    Caddy -->|"/api/fd · /api/ops · /api/replay"| services
    Caddy -->|"/yamcs"| Yamcs
    Caddy -.->|"signed in?"| Accounts

    CelesTrak[("CelesTrak<br/>element sets")] --> FD
    OpenMeteo[("Open-Meteo<br/>cloud cover")] --> Ops
    Sentinel2[("Sentinel-2 scenes<br/>Earth Search · AWS")] --> Ops
    GIBS[("NASA GIBS<br/>ground pictures")] --> Ops
    SatNOGS[("SatNOGS DB<br/>CatSat Frames")] --> Replay
    ESA[("ESA-ADB<br/>anomaly dataset")] --> Replay
    Ops --> Postgres[("PostgreSQL")]
    Accounts --> Postgres
    Ops -->|"events"| Yamcs
    Replay -->|"recorded Frames"| Yamcs
```

Caddy asks `accounts` about every request before passing it on, so nothing but the sign-in page
answers someone signed out. It also routes `/api/sim` and `/api/stations` to those two services' own HTTP APIs. A Scenario
run starts a second set of `sim`, `flight_dynamics` and `stations` with their own Yamcs instance.
`ops` steers them through `/instructor/` endpoints that Caddy never routes, so the operator's
screens can't see the injected faults until the debrief reveals them.

## One Pass, end to end

```mermaid
sequenceDiagram
    autonumber
    participant FD as flight_dynamics
    participant UI as Web UI
    participant Ops as ops
    participant Y as Yamcs
    participant GS as stations
    participant S as sim

    FD->>FD: new element set from CelesTrak
    FD-->>UI: Pass over Plana at 10:14, Sofia in view at 10:40
    UI->>Ops: save an Imaging Plan for Sofia
    Note over GS,S: 10:14 AOS: Plana can hear the spacecraft
    S->>GS: Telemetry Frames (CCSDS TM)
    GS->>Y: Frames in view
    Y-->>UI: decoded parameters, limit checks, alarms
    UI->>Y: PING and the plan's imaging Commands
    Y->>GS: TC Frames
    GS->>S: Commands in view
    S-->>Y: Command verification
    Note over GS,S: 10:22 LOS: the link is gone
    S->>S: 10:40 slew to TARGET, capture, store the Image
    Note over GS,S: next Pass: the onboard store comes down over S-band
    Y-->>Ops: capture report and file list
    Ops->>Ops: catalogue the Image with its quality and real cloud cover
    Ops->>Ops: once it is down, fetch its Sentinel-2 View
```

If the battery drops below its limit while out of contact, the Onboard Software enters safe mode
on its own. Yamcs raises the alarm at the next AOS, and `ops` tracks the Anomaly and the Safe mode
recovery Procedure run.

Once an Image is down, its **Sentinel-2 View** shows the real ground it covered: the latest clear
scene from before the capture, cut to the same square the globe draws.

<p align="center"><img src="docs/images/sentinel-2-view.jpg" width="560" alt="The Sentinel-2 View of an Image of Chengdu: the real city from 22 July 2026, joined from four Sentinel-2 tiles, with its date, its resolution and the note that BALKAN-2-SIM didn't take it"></p>
<p align="center"><sub>Chengdu, joined from four Sentinel-2 tiles. Contains modified Copernicus Sentinel data 2026.</sub></p>

## Several spacecraft

Each service is one process that hosts an app for every flying spacecraft, at `/69024/`, `/62611/`
and so on. Flight Dynamics keeps the fleet. The others pick up a new spacecraft within a second or
two, and `ops` makes its Yamcs instance from a template, so adding one restarts nothing. A part that
isn't ready is tried again until it is.

- **One spacecraft is active in each browser window.** Telemetry, Commands, Procedures and Images
  are its alone, and every Send button names it. Changing it clears any half-filled Command. The
  globe, the Passes, the alarms, the Logbook and the handover cover the whole fleet.
- **Station conflicts** are found a day ahead. Without a choice the station stays with the
  spacecraft whose Pass began first, to the end of that Pass.
- **The Pass Scheduler settles a day of conflicts at once**, about 90 with eight spacecraft. It gives
  each Pass points for priority, what waits, time without contact and quality, and shows what each
  spacecraft gains or loses. The stations follow the plan once the Operator approves it.
- **Four models, 3U, 6U, 8U and 16U**, take the same Commands and send the same packets. Their
  mass, power, wheels, imager and limits differ. Sizes, masses, arrays and imagers come from
  EnduroSat's and other makers' pages where they are published. What isn't comes from comparable
  products, and each figure says which.
- **The arrays stand at the side of the imager**, as in EnduroSat's photos, so a spacecraft can't
  point both. SUN turns the arrays to the Sun. NADIR points the imager at the Earth, and turns
  about it to keep the arrays as near the Sun as it can. The solar input is then lowest at noon and
  highest near the day and night line.
- **Some carry no imager.** A communications satellite such as CTC-0 is added without one. It then
  has no imager Commands, no Images and no Imaging Plans.
- **Retiring a spacecraft is permanent.** Its records stay readable, and it can't fly again. Thrax
  keeps at most 17 spacecraft over its life, retired ones included. BALKAN-2-SIM can't be retired,
  because the Scenarios fly it.
- **Automatic Passes fly the routine of the spacecraft nobody is flying.** A minute into each of
  their Passes, `ops` sends PING. That feeds the 48-hour command-loss watchdog. Then it sends a
  DUMP of what the Onboard store recorded since the last one. It stays out of a Pass the Operator
  is using, and sends nothing else. Safe mode stays the Operator's. Each spacecraft has a switch
  for it on the Spacecraft screen. It is on for the added ones and off for BALKAN-2-SIM, which is
  flown by hand.

<p align="center"><img src="docs/images/station-conflicts.jpg" width="900" alt="Station conflicts on the Ground Stations screen: BOTSAT-1-SIM and BALKAN-3-SIM both want Dubbo, with each one's Pass side by side and a button to give the station to the other"></p>

## What a Command will do

Commanding shows the spacecraft in 3D over the Earth. In contact it stands as its Telemetry
measures it. Out of contact it is a blue outline marked EXPECTED: where it should point, worked out
from the last ADCS mode heard, its orbit and the Sun. Choosing a Command that turns it draws a
dashed outline of where it would end up, before anything is sent.

Flight Dynamics works out the expected attitude with the same pointing law the Onboard Software
flies, so the two agree. The view loads by itself: a browser that can't draw it still gets the
words, and every Command still works.

<p align="center"><img src="docs/images/commanding-3d-view.jpg" width="900" alt="The Commanding screen between Passes: HUBBLE 6-SIM drawn in blue lines where it should be, in SUN over Niger by day, and a dashed outline of how it would turn if ADCS_MODE NADIR were sent"></p>

**Attitude** gives the same picture the whole screen, for following a Pass. A second camera looks
along the sunlight, so the arrays look as large as the power they give. The Pass runs along the
foot, with its eclipse and each Command sent in it, beside dials for the Sun's angle, the body rate
and the power.

On a spacecraft with an imager, a third camera looks through it at NASA's pictures of the ground,
with the square an Image taken now would cover. It gives the place, the width of the scene and the
metres a pixel, and says when an Image would be too dark.

<p align="center"><img src="docs/images/attitude.jpg" width="900" alt="The Attitude screen in a Pass over Svalbard: BALKAN-1-SIM, a 16U, measured with its arrays on the Sun and 77 watts from them, a small picture of it from the Sun, the Pass from AOS to LOS with the DUMP sent in it and where the sunlight returned, and three dials"></p>

## The services

| Service | Owns | Talks to |
|---|---|---|
| `flight_dynamics` | The fleet, element sets, Station conflicts, Pass and eclipse prediction, Imaging Opportunities over the Areas of Interest, the Expected attitudes | CelesTrak, the Sim Clock |
| `sim` | The true position, the Sim Clock, and the Onboard Software: power, thermal, ADCS (DETUMBLE, SUN, NADIR, TARGET), imager, onboard store, schedule | `stations` over UDP |
| `stations` | Which station can hear a spacecraft and which one it serves, link margin, Frame loss | `sim` and Yamcs over UDP, `flight_dynamics` |
| Yamcs | The XTCE spacecraft database, Telemetry decoding, limits and alarms, Command queue and verification, the archive | `stations` over UDP |
| `ops` | The Operator's Commands and alarm changes on their way to Yamcs, Logbook, Procedure runs, Anomalies, signed handovers, Scenario runs and debriefs, Image catalogue, Sentinel-2 Views, ground pictures, Imaging Plans | PostgreSQL, Yamcs, Open-Meteo, Earth Search, NASA GIBS |
| `replay` | Stretches of CatSat Frames, ESA weeks and their scoring | SatNOGS DB, Yamcs |
| `accounts` | Who may use Thrax, invitations, their sessions and roles, and the check Caddy makes on every request | PostgreSQL |

The shared packages carry no service logic: `astro` holds the orbit and physics maths, `pointing`
where each ADCS mode points, `links` the UDP link, `postgres` how a service opens its database,
`fleet` the spacecraft flown and how a service hosts them, and `element_sets`, `ground_stations` and `spacecraft_model` the shared data.

<p align="center"><img src="docs/images/ground-stations.jpg" width="900" alt="Ground Stations during a pass over Svalbard, which serves BALKAN-1-SIM: elevation, range, range rate, Eb/N0, link margin, Doppler shift and Frames received"></p>

## How the work is checked

- **Test-first against reference libraries.** Each formula is written test-first and held to
  Skyfield, SGP4 or a published standard where one exists: frames and look angles, eclipses,
  footprints, Doppler, link budget, CRC-16 and the CCSDS Frame layouts.
- **Worked examples.** Tests rebuild a hand-workable example from the code (a PING Command built
  octet by octet, a real CatSat beacon decoded byte by byte, an S-band Pass's data volume), so a
  number can be checked on paper.
- **Architecture rules as code.** Three `import-linter` contracts: services are independent,
  shared packages depend on no service, and the Onboard Software never reaches into the physics.
- **Decisions are written down.** `docs/adr/` records the choices that are hard to reverse: a
  hybrid Simulator shadowing the real orbit, Yamcs as the core, a canvas globe instead of Cesium,
  one Yamcs instance per spacecraft, and accounts of Thrax's own checked at the proxy.
- **One command checks everything.** `./manage.py check` runs format, lint, types (`ty`, `tsc`),
  the import contracts, about 1,150 Python tests and 800 web tests. The pre-commit hook runs it on
  every commit, and CI runs the same steps on every push, plus the tests against a real Yamcs and a
  scan of the history for secrets.

## Built with AI coding agents

Thrax was built with Claude Code and Codex working under written rules, with every change reviewed
before it lands. The setup is part of the repository:

- `AGENTS.md` (`CLAUDE.md` links to it) gives an agent the layout, the domain language and the
  commands.
- `.agents/rules/` are the coding, comment and writing standards that every change is held to.
- `.agents/hooks/` stop what an agent shouldn't do: an unsafe git command, a package newer than five
  days, an AI attribution line in a commit.
- `.agents/skills/` are the workflows: `test-first` for red-green-refactor, `code-review` for a
  two-axis review (standards and spec) run by independent sub-agents, `ui-review` and
  `ui-browser-test` for the interface in two real browsers, plus planning, debugging and
  commit skills.
- `GLOSSARY.md` fixes the domain words (Pass, Frame, Element set, Sim Clock) so humans and agents
  use the same ones.

The rules exist because agent output is often confidently wrong. A formula has to match a reference
library, a claim in a docstring has to match the code, and a UI change has to pass in a real
browser before it is committed.

## Requirements and quick start

You need **Docker** with Compose, and `python3` on the host to run `manage.py`, which uses only the
standard library. Python, Node, pnpm, Java and Maven all live in the containers.

```bash
git clone https://github.com/TeodorZlatanov/thrax.git
cd thrax
cp .env.example .env
./manage.py up
```

`up` builds the images, installs exactly what the lockfiles say into Docker volumes and starts the
stack. `ops` migrates its database when it starts. The first start downloads Yamcs from Maven
Central and takes a few minutes. `docker compose logs -f yamcs` shows the progress.

| | |
|---|---|
| Operator UI | http://localhost:8080 |
| Yamcs web interface | http://localhost:8080/yamcs/ |

Every port is bound to `127.0.0.1`. The first time you open Thrax, it asks you to create the first
account, and from then on to sign in. If you forget the password,
`./manage.py password-link <username>` prints a link to choose a new one. The first account can act
as Operator, who flies the spacecraft, or as Instructor, who runs Scenarios, one at a time. Yamcs's
web interface shows everything and changes nothing.

To let someone else in, open **Accounts** from the menu at the foot of the rail, choose their roles
and send them the link it makes. Thrax sends nothing itself.

**Optional data.** The live mission and the Scenarios need nothing more. Replay has two sources
that need setup:

- **CatSat from SatNOGS:** register at [db.satnogs.org](https://db.satnogs.org/) (free), and put
  the API token in `.env` as `THRAX_SATNOGS_TOKEN`.
- **ESA anomaly weeks:** download `ESA-Mission2.zip` (4.1 GB) from
  [Zenodo record 12528696](https://zenodo.org/records/12528696) into `data/esa-adb/`.

For the editor, the **Dev Containers** extension opens the same toolbox container
(`.devcontainer.json`).

## Everyday commands

Everything runs through `./manage.py`; `./manage.py help` lists it all.

```bash
./manage.py up                  # install from the lockfiles, then start the stack
./manage.py down                # stop it
./manage.py logs ops            # follow one service's logs
./manage.py sh                  # a shell in the toolbox container

./manage.py format              # ruff and oxfmt
./manage.py check               # format check, lint, types, import contracts, all tests
./manage.py test-yamcs          # the tests that need the running Yamcs
./manage.py run pytest src/thrax/astro   # any command, in the toolbox

./manage.py uv add httpx        # a Python package; the lockfile changes in your tree
./manage.py pnpm --filter thrax-web add d3-array
./manage.py hooks               # turn on the git hooks (once per clone)
```

## Repository layout

```
thrax/
  pyproject.toml  uv.lock  alembic.ini       the Python project
  manage.py                                  every project command
  compose.yaml  dev.Dockerfile  yamcs.Dockerfile  Caddyfile
  GLOSSARY.md  AGENTS.md                     the domain language and the agent guide
  docs/adr/  docs/agents/                    decisions, and how agents work in this repo
  operations/
    procedures/                              flight Procedures, one YAML file each
    scenarios/                               training Scenarios and their recorded element sets
    targets/                                 Areas of Interest for imaging
  src/
    thrax/                                   one Python package, one process per service
      astro/                                 orbit and physics maths
      sim/  sim/onboard/                     the Simulator and the Onboard Software
      flight_dynamics/  stations/  ops/  replay/
      fleet/  links/  pointing/  element_sets/  ground_stations/  spacecraft_model/
    web/                                     React 19 + Vite, the operator UI
    yamcs/                                   Yamcs config, XTCE databases, Java extensions
  tools/                                     the Playwright browsers for UI tests
  .agents/                                   rules, hooks and skills for coding agents
```

## Supply chain guards

Third-party code is kept on a short leash, in the lockfile settings and in the containers:

- **Releases younger than five days are not installed**: `exclude-newer = "5 days"` for uv and
  `minimumReleaseAge: 7200` for pnpm. A compromised release is usually caught and pulled within
  that window. Yamcs is pinned in `src/yamcs/pom.xml` and bumped only after checking its date.
- **Install scripts don't run**: pnpm skips dependency build scripts, and the packages live in
  Docker volumes, so the host never runs them.
- **The containers are locked down**: every capability dropped, no privilege escalation, a
  read-only root, and a process limit (`compose.yaml`).

## Road to prod

Thrax is a complete system that runs on one machine with Docker Compose. It is not deployed
anywhere. This is what is still to do before it could run as a production service:

- **Names on records.** Everyone signs in with their own account and acts as a Viewer, an Operator
  or an Instructor, checked at the proxy for every request. Records don't say yet who made them.
- **Hosting.** Sessions travel over plain HTTP on `localhost`, and whoever opens a new Thrax first
  makes the first account. Both have to change before it is reachable from anywhere else.
- **Live updates.** Telemetry, Commands, the Command queue and alarms arrive over Yamcs's
  WebSocket. Thrax's own services are still polled, and `ops` should push its changes the same way.
- **Delivery.** CI checks every push, but there is no production image and no deploy yet. The
  images need building, hardening and scanning first.
- **Telemetry at scale.** Each spacecraft has its own Yamcs archive. Long-term and cross-fleet
  queries need a store keyed by spacecraft, parameter and time.
- **A larger fleet.** Eight spacecraft fly in one process of each service. Past that the
  Simulator and the Ground Station Emulator need sharding by spacecraft.

## Data sources

- Orbits: [CelesTrak](https://celestrak.org/) GP data for each satellite flown, by its NORAD number.
- Cloud cover: [Open-Meteo](https://open-meteo.com/) historical weather API, the measured cloud
  cover at each Image's place and hour.
- Ground under the imager: Blue Marble with relief and bathymetry, 500 m a pixel. We acknowledge the
  use of imagery provided by services from NASA's
  [Global Imagery Browse Services](https://nasa-gibs.github.io/gibs-api-docs/) (GIBS), part of
  NASA's Earth Science Data and Information System (ESDIS).
- Sentinel-2 Views: true-colour Level-2A scenes from the
  [Copernicus Sentinel-2](https://sentinels.copernicus.eu/copernicus/sentinel-2) mission, free to
  use. Element 84's [Earth Search](https://github.com/Element84/earth-search) finds the scene, and
  its pixels come from Element 84's public bucket on AWS. Contains modified Copernicus Sentinel
  data 2026.
- CatSat Frames: [SatNOGS DB](https://db.satnogs.org/), CC BY-SA 4.0.
- ESA anomaly dataset: [ESA-ADB](https://zenodo.org/records/12528696), CC BY 3.0 IGO.
- Thrax Orbital and its spacecraft are fictional. Only the orbits they follow are real.

## License

[MIT](LICENSE)
