"""HTTP interface of the ops service: the Logbook and the Procedure runs, kept in PostgreSQL."""

import asyncio
import logging
import math
import os
import random
from collections.abc import AsyncGenerator, Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager, contextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal
from xml.etree import ElementTree

from fastapi import FastAPI, HTTPException, Query, Response
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field, StringConstraints

from thrax.fleet.registry import BALKAN_2, MOST_FLYING, FleetSpacecraft, first_fleet, flying
from thrax.ground_stations.catalogue import load_station_catalogue
from thrax.ops.alarm_entries import AlarmWatcher
from thrax.ops.anomalies import (
    Anomalies,
    Anomaly,
    AnomalyNotFound,
    AnomalyState,
    AnomalySummary,
    ChangeRefused,
    NeedsResolution,
    NewLink,
    NewView,
)
from thrax.ops.automatic_passes import (
    AutomaticPassWatcher,
    SpacecraftAutomaticPass,
    last_automatic_pass,
)
from thrax.ops.checks import read_check
from thrax.ops.choice_entries import ChoicesClient, ChoicesSource, ChoiceWatcher
from thrax.ops.cloud_cover import (
    OPEN_METEO_URL,
    CloudCoverCache,
    CloudCoverSource,
    CloudCoverWatcher,
    OpenMeteoClient,
)
from thrax.ops.command_entries import CommandWatcher
from thrax.ops.database import upgrade_schema
from thrax.ops.debriefs import (
    AlreadySigned,
    Debrief,
    DebriefRun,
    Reflection,
    Reflections,
    comparison,
    debrief_faults,
    listed,
    measured,
    timeline,
)
from thrax.ops.earth_search import EARTH_SEARCH_URL, EarthSearchClient, SceneSearch
from thrax.ops.event_alarms import EventWatcher
from thrax.ops.fault_kinds import FaultSettings
from thrax.ops.fleet_client import FleetClient, FleetSource, KnownFleet
from thrax.ops.fleet_entries import FleetSettingWatcher
from thrax.ops.fleet_watchers import FleetWatchers, InstanceStatus
from thrax.ops.flight_dynamics_client import FlightDynamicsClient, FlightDynamicsSource
from thrax.ops.ground_pictures import GIBS_URL, GibsClient, GroundPictures, Tile
from thrax.ops.handovers import (
    DraftOutOfDate,
    Handover,
    HandoverNotFound,
    HandoverReport,
    Handovers,
)
from thrax.ops.images import LOOK_BACK as IMAGES_LOOK_BACK
from thrax.ops.images import (
    DownlinkResumer,
    FileDownlink,
    Image,
    Images,
    ImageWatcher,
    PayloadStore,
    file_downlinks,
    of_mission,
    payload_store,
)
from thrax.ops.imaging_plans import (
    CaptureWatcher,
    DraftPlan,
    ImagingPlans,
    ImagingPlanStore,
    plan_commands,
    plan_problems,
    store_bytes,
)
from thrax.ops.kept_views import CataloguedImage, SentinelViews, ViewReader, ViewWatcher
from thrax.ops.live_start import LiveStart, live_start
from thrax.ops.logbook import LIVE, NEWEST_AT_MOST, EntryKind, Logbook, LogbookEntry, NotANote
from thrax.ops.mdb import MdbNames, read_mdb_names
from thrax.ops.mode_entries import ModeWatcher
from thrax.ops.offset_watcher import OffsetWatcher
from thrax.ops.pass_entries import PassWatcher
from thrax.ops.pass_planning import PlannedFrom, add_pass_plan_routes
from thrax.ops.pass_plans import PassPlans
from thrax.ops.procedures import Procedure, load_procedures
from thrax.ops.replay_truth import ReplayTruthClient, ReplayTruthSource, TruthUnavailable
from thrax.ops.replay_weeks import (
    Mark,
    MarkOutOfWeek,
    MarkRequest,
    NoSuchMark,
    ReplayWeeks,
    Revealed,
    WeekRevealed,
    WeekSummary,
)
from thrax.ops.run_watchers import RunWatchers
from thrax.ops.runs import (
    CantBeRun,
    CommandAlreadySent,
    NotReady,
    NotTheCurrentStep,
    Run,
    RunActive,
    RunNotFound,
    Runs,
    RunSummary,
    StepOutcome,
    StepRecord,
    current_step,
)
from thrax.ops.scenario_runner import (
    AlreadyRevealed,
    NoRun,
    NoScenarioServices,
    NotInjected,
    ScenarioRunner,
    ServicesDown,
)
from thrax.ops.scenario_runs import RunFault, RunInProgress, ScenarioRun, ScenarioRuns
from thrax.ops.scenario_services import (
    SCENARIO_YAMCS_INSTANCE,
    ScenarioGround,
    ScenarioServices,
    ScenarioServiceSet,
    ScenarioSimulator,
    ScenarioYamcs,
)
from thrax.ops.scenarios import load_scenarios
from thrax.ops.sentinel_view import sentinel_view
from thrax.ops.spacecraft_instances import SpacecraftInstances, YamcsInstances
from thrax.ops.stations_client import StationsClient, StationsSource
from thrax.ops.watchdog import (
    QUEUED_AT_MOST,
    WATCHDOGS,
    SpacecraftWatchdog,
    watchdog_runs_out_at,
)
from thrax.ops.yamcs_client import YamcsClient, YamcsSource
from thrax.spacecraft_model.figures import ModelName

CONTACT_EVERY_S = 5.0
PASSES_EVERY_S = 30.0
COMMANDS_EVERY_S = 5.0
MODES_EVERY_S = 60.0
ALARMS_EVERY_S = 5.0
ELEMENT_SET_EVERY_S = 300.0

COMMAND_LOOK_BACK = timedelta(minutes=1)
RUNS_AT_MOST = 100
HANDOVERS_AT_MOST = 100
# Often enough that a run ends within a second of its planned length, even at 60x.
SCENARIO_EVERY_S = 1.0
# A Pass holds the run's clock at 1x, so its AOS entry is as prompt as the Live Mission's.
RUN_CHECKS_EVERY_S = 2.0
# Housekeeping comes down once a second in a Pass; a look this often keeps ONBOARD_OFFSET fresh.
OFFSET_EVERY_S = 5.0
# A capture report waits for a Pass anyway, so a look every half minute is prompt enough.
IMAGES_EVERY_S = 30.0
CLOUD_COVER_EVERY_S = 60.0
VIEWS_EVERY_S = 60.0
# A paused File Downlink loses the Pass's seconds until it resumes, so look often.
RESUME_EVERY_S = 3.0
# Every check of an added spacecraft runs on one beat, the Live Mission's for contact.
FLEET_EVERY_S = 5.0

AUTOMATIC_PASSES_LOOK_BACK = timedelta(hours=24)
"""How far back S17's last Automatic Pass is looked for: a Pass comes every few hours."""

REPOSITORY = Path(__file__).resolve().parents[3]
PROCEDURES_DIRECTORY = REPOSITORY / "operations" / "procedures"
SCENARIOS_DIRECTORY = REPOSITORY / "operations" / "scenarios"
SPACECRAFT_DATABASE = (
    REPOSITORY / "src" / "yamcs" / "src" / "main" / "yamcs" / "mdb" / "balkan2.xml"
)

logger = logging.getLogger(__name__)


class NewNote(BaseModel):
    """A note the Operator writes; `corrects` names the note it puts right, if any."""

    text: str = Field(min_length=1)
    corrects: int | None = None


type Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


type Mission = Annotated[str, Query(pattern=r"^(live(-[0-9]+)?|[0-9]+)$")]
"""Whose records a request reads or writes: `live` for BALKAN-2-SIM's Live Mission, `live-` and the
catalogue number for another spacecraft's, or a Scenario run's id."""

type MissionOrFleet = Annotated[str, Query(pattern=r"^(fleet|live(-[0-9]+)?|[0-9]+)$")]
"""Whose records a request reads: one mission's, or with `fleet` every spacecraft's together."""

FLEET = "fleet"


@dataclass(frozen=True)
class SpacecraftServices:
    """One added spacecraft's services, as the ops service reads them."""

    stations: StationsSource
    flight_dynamics: FlightDynamicsSource
    yamcs: YamcsSource


class _OnlyTheFirst:
    """The fleet when none is given: BALKAN-2-SIM alone."""

    def read(self) -> list[FleetSpacecraft]:
        return first_fleet(datetime.now(UTC))[:1]


@dataclass(frozen=True)
class MissionRecords:
    """One mission's records, the Yamcs instance its checks read, and its clock."""

    logbook: Logbook
    runs: Runs
    anomalies: Anomalies
    yamcs: YamcsSource
    now: Callable[[], datetime]
    flight_dynamics: FlightDynamicsSource | None = None
    """None for a run with no Scenario Flight Dynamics, as in tests."""
    model: ModelName = "6U"
    has_imager: bool = True
    """The spacecraft model the mission flies."""


class NewCapture(BaseModel):
    """An Imaging Opportunity to capture, by its id, and the bands to take."""

    opportunity_id: str
    bands: Literal["PAN", "ALL"]


class DraftEnding(BaseModel):
    """The ADCS mode the Draft plan leaves BALKAN-2-SIM in."""

    ending_adcs_mode: Literal["NADIR", "SUN"]


class UplinkedCommands(BaseModel):
    """The ids Yamcs gave the Draft's Commands, in the order the Draft listed them."""

    command_ids: list[Annotated[str, StringConstraints(min_length=1)]]


class NewReflection(BaseModel):
    """The Operator's reflection: what went well, and what they would do differently."""

    went_well: Text
    do_differently: Text


class RunFaults(BaseModel):
    """A run's Faults as S13 may see them: the drawn ones only once revealed."""

    revealed: bool
    faults: list[RunFault]


class EndedRun(ScenarioRun):
    """A run with its Faults, the truth, once it has ended."""

    faults: list[RunFault]


class NewFault(BaseModel):
    """A Fault to inject, with its settings."""

    fault: FaultSettings


class ClockChange(BaseModel):
    """The Instructor's clock setting: a speed, and whether the clock is paused."""

    speed: Literal[1, 10, 60]
    paused: bool


class NewScenarioRun(BaseModel):
    """Which Scenario to start, and from where: its file's start, or the Live Mission's state."""

    scenario_id: str
    start: Literal["file", "live"] = "file"


class ListedScenario(BaseModel):
    """A Scenario as S13 lists it: what it is, where its clock starts, and its last run's end."""

    id: str
    title: str
    version: int | None
    purpose: str | None
    length_hours: float | None
    faults: list[str]
    starts_at: datetime | None
    problem: str | None
    last_run_ended_at: datetime | None


class ListedProcedure(Procedure):
    """A Procedure as S10 lists it, with its newest run, if it has one."""

    last_run: RunSummary | None


type Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class NewAnomaly(BaseModel):
    """An Anomaly to open, with the first links and views it comes with from S9 or S11."""

    title: Text
    description: str = ""
    links: list[NewLink] = []
    views: list[NewView] = []


class AnomalyEdit(BaseModel):
    """A new title or description; a field left out stays as it is."""

    title: Text | None = None
    description: str | None = None


class StateRequest(BaseModel):
    """The state to move an Anomaly to; CLOSED needs a resolution."""

    state: AnomalyState
    resolution: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None


class NewHandover(BaseModel):
    """A handover to sign: the range it covers, the drafted report, and the summary."""

    covers_from: datetime
    covers_to: datetime
    report: HandoverReport
    summary: Text


class ReplayWeek(BaseModel):
    """An ESA week's marks, and once it is revealed, its labels and score (null until then)."""

    week_start: date
    marks: list[Mark]
    revealed: Revealed | None


class DraftStart(BaseModel):
    """When the next handover's draft starts."""

    covers_from: datetime


class SignOff(BaseModel):
    """Sign off the current step; `fail` fails a Telemetry check that has no fresh value."""

    fail: bool = False


class SentCommand(BaseModel):
    """The Command a Command step sent, by the id Yamcs gave it."""

    command_id: Annotated[str, StringConstraints(min_length=1)]


class WithReason(BaseModel):
    """Skip a step or abort a run, which always says why."""

    reason: Reason


async def _every(seconds: float, check: Callable[[], None]) -> None:
    """Run `check` every `seconds`, off the event loop; a failure is logged and tried again."""
    while True:
        try:
            await asyncio.to_thread(check)
        except Exception:
            logger.exception("A Logbook check failed; it runs again in %s s", seconds)
        await asyncio.sleep(seconds)


def create_app(
    *,
    database_url: str,
    stations: StationsSource,
    flight_dynamics: FlightDynamicsSource,
    yamcs: YamcsSource,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    contact_every_s: float = CONTACT_EVERY_S,
    passes_every_s: float = PASSES_EVERY_S,
    commands_every_s: float = COMMANDS_EVERY_S,
    modes_every_s: float = MODES_EVERY_S,
    alarms_every_s: float = ALARMS_EVERY_S,
    element_set_every_s: float = ELEMENT_SET_EVERY_S,
    scenario_services: ScenarioServices | None = None,
    scenario_yamcs: YamcsSource | None = None,
    scenario_stations: StationsSource | None = None,
    scenario_flight_dynamics: FlightDynamicsSource | None = None,
    run_checks_every_s: float = RUN_CHECKS_EVERY_S,
    scenario_every_s: float = SCENARIO_EVERY_S,
    offset_every_s: float = OFFSET_EVERY_S,
    images_every_s: float = IMAGES_EVERY_S,
    resume_every_s: float = RESUME_EVERY_S,
    cloud_cover: CloudCoverSource | None = None,
    replay_truth: ReplayTruthSource | None = None,
    cloud_cover_every_s: float = CLOUD_COVER_EVERY_S,
    scene_search: SceneSearch | None = None,
    read_view: ViewReader = sentinel_view,
    views_every_s: float = VIEWS_EVERY_S,
    wall_clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    draws: random.Random | None = None,
    procedures_directory: Path = PROCEDURES_DIRECTORY,
    scenarios_directory: Path = SCENARIOS_DIRECTORY,
    spacecraft_database: Path = SPACECRAFT_DATABASE,
    fleet: FleetSource | None = None,
    instances: SpacecraftInstances | None = None,
    services_of: Callable[[FleetSpacecraft], SpacecraftServices] | None = None,
    fleet_every_s: float = FLEET_EVERY_S,
    station_choices: ChoicesSource | None = None,
    ground_pictures: GroundPictures | None = None,
) -> FastAPI:
    """Build the ops service on the PostgreSQL at `database_url`, upgrading its schema at start.

    While it runs, it writes the Logbook's pass entries from `stations`, every `contact_every_s`
    for AOS and every `passes_every_s` for the pass log, and its Command entries from `yamcs`'s
    command history every `commands_every_s`, and its mode entries from the Mode's and the ADCS
    mode's value ranges every `modes_every_s`, and its alarm entries from Yamcs's alarm archive
    every `alarms_every_s`. It posts the events that raise alarms Yamcs can't raise itself: the
    stations Offline and each failed Command, checked with contact and the command history, and
    the element set stale from `flight_dynamics`, every `element_set_every_s`. `now` times the
    Operator's notes and Procedure runs. The Live Mission's Sim Clock runs at real time, so the
    service's own UTC clock is the Sim Clock's.

    `stations`, `flight_dynamics` and `yamcs` are BALKAN-2-SIM's. For every other spacecraft
    `fleet` says is flying, it keeps a Yamcs instance through `instances` and, every
    `fleet_every_s`, writes that spacecraft's records from what `services_of` gives, and the
    Operator's choices between two spacecraft at a station, from `station_choices`.

    Each request names its mission: `live`, or a Scenario run whose records are kept apart, its
    checks read from `scenario_yamcs` (none: `yamcs`) and its times from the run's clock. While a
    run is active, its own watchers write its entries from `scenario_stations`,
    `scenario_flight_dynamics` and `scenario_yamcs` every `run_checks_every_s` (no stations: none).

    It sets ONBOARD_OFFSET in `yamcs` from each new Housekeeping packet every `offset_every_s`,
    and adds each Image a capture report tells of to the catalogue every `images_every_s`. Every
    `resume_every_s` it resumes the paused File Downlinks while an S-band station is in contact.
    Every `cloud_cover_every_s` it gives each mission's Images their cloud cover from
    `cloud_cover` (none: they stay unknown), asking only for hours over by `wall_clock`.
    Every `views_every_s` it fetches one downlinked Image's Sentinel-2 View, whatever its mission,
    cut by `read_view` from a scene `scene_search` finds (none: no View is fetched).

    It runs Scenarios on `scenario_services` (none: every start fails as if they were down),
    drawing their Faults with `draws` (none: seeded from the system), and
    looks at the active run's clock every `scenario_every_s`, ending it at its planned length or
    when its Simulator was restarted.

    It reads the Procedure files in `procedures_directory` and the Scenario files in
    `scenarios_directory` once, checking their Commands, parameters and settings against the XTCE
    file at `spacecraft_database`.
    """
    pool = ConnectionPool(database_url, open=False)
    logbook = Logbook(pool)
    run_yamcs = scenario_yamcs or yamcs
    passes = PassWatcher(stations, logbook)
    commands = CommandWatcher(yamcs, logbook, now)
    modes = ModeWatcher(yamcs, logbook, now)
    alarms = AlarmWatcher(yamcs, logbook, now)
    events = EventWatcher(stations, flight_dynamics, yamcs, now)
    offsets = OffsetWatcher(yamcs)
    images = ImageWatcher(yamcs, Images(pool), now)
    resumer = DownlinkResumer(yamcs, stations, now)
    captures = CaptureWatcher(ImagingPlanStore(pool), Images(pool), now)
    weather = None if cloud_cover is None else (CloudCoverCache(pool), cloud_cover, wall_clock)
    live_weather = None if weather is None else CloudCoverWatcher(Images(pool), *weather)
    known_fleet = KnownFleet(fleet or _OnlyTheFirst())
    sentinel_views = SentinelViews(pool, lambda mission: model_of(mission))
    view_watcher = (
        None
        if scene_search is None
        else ViewWatcher(sentinel_views, scene_search, read_view, wall_clock)
    )
    runs = Runs(pool)
    anomalies = Anomalies(pool)
    handovers = Handovers(pool)
    replay_weeks = ReplayWeeks(pool)
    names = _names(spacecraft_database)
    procedures = {
        procedure.id: procedure for procedure in load_procedures(procedures_directory, names)
    }
    scenarios = {scenario.id: scenario for scenario in load_scenarios(scenarios_directory, names)}
    scenario_runs = ScenarioRuns(pool)
    reflections = Reflections(pool)

    def measure_run(run: ScenarioRun) -> None:
        """Measure ended `run`'s Faults from its Yamcs archive and records, and keep the times."""
        results = measured(
            run,
            scenario_runs.faults(run.id),
            yamcs=run_yamcs,
            anomalies=Anomalies(pool, str(run.id)),
            logbook=Logbook(pool, str(run.id)),
        )
        if results is None:
            logger.warning("Run %s's Yamcs archive can't be read; it is measured later", run.id)
            return
        at = datetime.now(UTC)
        for fault_id, times in results:
            scenario_runs.record_times(
                fault_id,
                detect_s=times.detect_s,
                diagnose_s=times.diagnose_s,
                recover_s=times.recover_s,
                at=at,
            )

    runner = ScenarioRunner(
        scenario_runs,
        scenario_services or NoScenarioServices(),
        draws=draws,
        on_end=measure_run,
    )
    live = MissionRecords(
        logbook=logbook,
        runs=runs,
        anomalies=anomalies,
        yamcs=yamcs,
        now=now,
        flight_dynamics=flight_dynamics,
    )

    def model_of(mission: str) -> ModelName | None:
        """The spacecraft model a mission flies; None while its spacecraft isn't known yet.

        Every Scenario run flies BALKAN-2-SIM's.
        """
        if mission == LIVE or not mission.startswith(LIVE):
            return "6U"
        spacecraft = known_fleet.of_mission(mission)
        return None if spacecraft is None else spacecraft.model

    def automatic_passes_of(
        mission: str, stations: StationsSource, yamcs: YamcsSource
    ) -> AutomaticPassWatcher:
        """Return the Automatic Pass watcher of the Live spacecraft whose mission is `mission`."""
        mission_runs = Runs(pool, mission)

        def switch() -> bool:
            # Read again, not from the last refresh: turned off, nothing more may go up.
            known_fleet.refresh()
            spacecraft = known_fleet.of_mission(mission)
            return (
                spacecraft is not None
                and spacecraft.automatic_passes
                and spacecraft.retired_at is None
            )

        return AutomaticPassWatcher(
            switch=switch,
            stations=stations,
            yamcs=yamcs,
            procedure_active=lambda: mission_runs.active() is not None,
            now=now,
        )

    live_automatic_passes = automatic_passes_of(LIVE, stations, yamcs)

    def watch(spacecraft: FleetSpacecraft) -> RunWatchers:
        """Return the watchers of a spacecraft added beside BALKAN-2-SIM."""
        assert services_of is not None
        services = services_of(spacecraft)
        mission = spacecraft.mission
        return RunWatchers(
            mission,
            Logbook(pool, mission),
            stations=services.stations,
            flight_dynamics=services.flight_dynamics,
            yamcs=services.yamcs,
            now=now,
            images=Images(pool, mission),
            plans=ImagingPlanStore(pool, mission, spacecraft.model),
            cloud_cover=weather,
            automatic_passes=automatic_passes_of(mission, services.stations, services.yamcs),
        )

    fleet_watchers = (
        None
        if instances is None or services_of is None
        else FleetWatchers(known_fleet, instances, watch)
    )

    choice_watcher = (
        None
        if station_choices is None
        else ChoiceWatcher(station_choices, known_fleet, lambda mission: Logbook(pool, mission))
    )
    setting_watcher = FleetSettingWatcher(known_fleet, lambda mission: Logbook(pool, mission))

    run_watchers: RunWatchers | None = None

    def watch_the_run() -> None:
        """Check the active run's services, with watchers made fresh for each run."""
        nonlocal run_watchers
        active = scenario_runs.active()
        if active is None or scenario_stations is None or scenario_flight_dynamics is None:
            run_watchers = None
            return
        if run_watchers is None or run_watchers.mission != str(active.id):
            mission = str(active.id)
            run_watchers = RunWatchers(
                mission,
                Logbook(pool, mission),
                stations=scenario_stations,
                flight_dynamics=scenario_flight_dynamics,
                yamcs=run_yamcs,
                now=runner.scenario_now,
                images=Images(pool, mission),
                plans=ImagingPlanStore(pool, mission),
                cloud_cover=weather,
                automatic_passes=None,
            )
        run_watchers.check()

    def with_truth[Run: ScenarioRun | None](run: Run) -> Run | EndedRun:
        """Add an ended run's Faults; a run still going keeps its truth to itself."""
        if run is None or run.ended_at is None:
            return run
        return EndedRun(**run.model_dump(), faults=scenario_runs.faults(run.id))

    def scenario_now() -> datetime:
        try:
            return runner.scenario_now()
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    def of(mission: str, *, writing: bool = False) -> MissionRecords:
        """Return `mission`'s records; writing to a run that has ended is refused with 409."""
        if mission == LIVE:
            return live
        if mission.startswith(LIVE):
            return of_spacecraft(mission, writing=writing)
        active = scenario_runs.active()
        if writing and (active is None or str(active.id) != mission):
            raise HTTPException(409, "The run has ended.")
        return MissionRecords(
            logbook=Logbook(pool, mission),
            runs=Runs(pool, mission),
            anomalies=Anomalies(pool, mission),
            yamcs=run_yamcs,
            now=scenario_now,
            flight_dynamics=scenario_flight_dynamics,
        )

    def of_spacecraft(mission: str, *, writing: bool) -> MissionRecords:
        """Return an added spacecraft's records; writing to a retired one's is refused."""
        spacecraft = known_fleet.of_mission(mission)
        if spacecraft is None and services_of is not None and not known_fleet.is_known:
            raise HTTPException(503, "Flight Dynamics isn't responding, so the fleet isn't known.")
        if spacecraft is None or services_of is None:
            raise HTTPException(404, f"There is no mission {mission}")
        if writing and spacecraft.retired_at is not None:
            raise HTTPException(409, f"{spacecraft.name} is retired. Its records don't change.")
        services = services_of(spacecraft)
        return MissionRecords(
            logbook=Logbook(pool, mission),
            runs=Runs(pool, mission),
            anomalies=Anomalies(pool, mission),
            yamcs=services.yamcs,
            now=now,
            flight_dynamics=services.flight_dynamics,
            model=spacecraft.model,
            has_imager=spacecraft.has_imager,
        )

    def logbook_of(mission: str) -> Logbook:
        """Return `mission`'s Logbook to read, or with `fleet` every spacecraft's as one."""
        if mission == FLEET:
            return Logbook(pool, reads=known_fleet.live_missions())
        return of(mission).logbook

    def checked_view(view: NewView) -> NewView:
        """Refuse a view of an unknown parameter, or one that ends before it starts, with 422."""
        if view.parameter not in names.parameters:
            raise HTTPException(422, f"{view.parameter} isn't a Telemetry parameter")
        if view.end <= view.start:
            raise HTTPException(422, "End must be after the start")
        return view

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        upgrade_schema(database_url)
        pool.open(wait=True)
        watchers = [
            asyncio.create_task(_every(contact_every_s, passes.check_contact)),
            asyncio.create_task(_every(passes_every_s, passes.check_passes)),
            asyncio.create_task(_every(commands_every_s, commands.check)),
            asyncio.create_task(_every(modes_every_s, modes.check)),
            asyncio.create_task(_every(alarms_every_s, alarms.check)),
            asyncio.create_task(_every(contact_every_s, events.check_stations)),
            asyncio.create_task(_every(commands_every_s, events.check_commands)),
            asyncio.create_task(_every(element_set_every_s, events.check_element_set)),
            asyncio.create_task(_every(scenario_every_s, runner.watch)),
            asyncio.create_task(_every(offset_every_s, offsets.check)),
            asyncio.create_task(_every(images_every_s, images.check)),
            asyncio.create_task(_every(images_every_s, captures.check)),
            asyncio.create_task(_every(resume_every_s, resumer.check)),
            asyncio.create_task(_every(run_checks_every_s, watch_the_run)),
            asyncio.create_task(_every(contact_every_s, live_automatic_passes.check)),
        ]
        if fleet_watchers is not None:
            watchers.append(asyncio.create_task(_every(fleet_every_s, fleet_watchers.check)))
        if choice_watcher is not None:
            watchers.append(asyncio.create_task(_every(fleet_every_s, choice_watcher.check)))
        watchers.append(asyncio.create_task(_every(fleet_every_s, setting_watcher.check)))
        if live_weather is not None:
            watchers.append(asyncio.create_task(_every(cloud_cover_every_s, live_weather.check)))
        if view_watcher is not None:
            watchers.append(asyncio.create_task(_every(views_every_s, view_watcher.check)))
        try:
            yield
        finally:
            for watcher in watchers:
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
            if ground_pictures is not None:
                await ground_pictures.close()
            pool.close()

    app = FastAPI(title="Thrax ops", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report that the service is up."""
        return {"status": "ok"}

    def planned_from(spacecraft: FleetSpacecraft) -> PlannedFrom:
        """Return what a flying spacecraft's part of the Pass plan is read from."""
        services = (
            SpacecraftServices(stations, flight_dynamics, yamcs)
            if spacecraft.mission == LIVE or services_of is None
            else services_of(spacecraft)
        )
        return PlannedFrom(
            stations=services.stations,
            flight_dynamics=services.flight_dynamics,
            yamcs=services.yamcs,
            images=Images(pool, spacecraft.mission).all,
        )

    if station_choices is not None:
        add_pass_plan_routes(
            app,
            fleet=known_fleet,
            source_of=planned_from,
            conflicts=station_choices,
            stations=load_station_catalogue(),
            plans=PassPlans(pool),
            now=now,
        )

    @app.get("/automatic-passes")
    def read_automatic_passes() -> list[SpacecraftAutomaticPass]:
        """Return each flying spacecraft's last Automatic Pass of the last day, in fleet order."""
        since = now() - AUTOMATIC_PASSES_LOOK_BACK

        def last_of(spacecraft: FleetSpacecraft) -> SpacecraftAutomaticPass:
            records = of(spacecraft.mission).yamcs.commands_since(since)
            return SpacecraftAutomaticPass(
                mission=spacecraft.mission,
                known=records is not None,
                last=None if records is None else last_automatic_pass(records),
            )

        # Side by side, so one spacecraft's slow Yamcs instance doesn't hold up the others'.
        with ThreadPoolExecutor(MOST_FLYING, thread_name_prefix="automatic-passes") as threads:
            return list(threads.map(last_of, flying(known_fleet.refresh())))

    @app.get("/watchdogs")
    def read_watchdogs() -> list[SpacecraftWatchdog]:
        """Return when each flying spacecraft's watchdog runs out, in fleet order."""
        at = now()

        def watchdog_of(spacecraft: FleetSpacecraft) -> SpacecraftWatchdog:
            watchdog = WATCHDOGS[spacecraft.model]
            records = of(spacecraft.mission).yamcs.commands_since(at - watchdog - QUEUED_AT_MOST)
            return SpacecraftWatchdog(
                mission=spacecraft.mission,
                known=records is not None,
                runs_out_at=None
                if records is None
                else watchdog_runs_out_at(
                    records, added_at=spacecraft.added_at, watchdog=watchdog, now=at
                ),
            )

        # Side by side, so one spacecraft's slow Yamcs instance doesn't hold up the others'.
        with ThreadPoolExecutor(MOST_FLYING, thread_name_prefix="watchdogs") as threads:
            return list(threads.map(watchdog_of, flying(known_fleet.refresh())))

    @app.get("/fleet-status")
    def read_fleet_status() -> list[InstanceStatus]:
        """Return whether each added spacecraft's Yamcs instance is up."""
        return [] if fleet_watchers is None else fleet_watchers.statuses()

    @app.get("/logbook", responses={422: {"description": "No day, limit or start"}})
    def read_logbook(
        day: date | None = None,
        kind: Annotated[list[EntryKind] | None, Query()] = None,
        limit: Annotated[int | None, Query(ge=1, le=NEWEST_AT_MOST)] = None,
        since: datetime | None = None,
        mission: MissionOrFleet = LIVE,
    ) -> list[LogbookEntry]:
        """Return a day's entries or the newest `limit`, newest first; or `since`, oldest first."""
        if day is not None:
            return logbook_of(mission).on_day(day, frozenset(kind) if kind else None)
        if since is not None:
            return logbook_of(mission).since(since, frozenset(kind) if kind else None)
        if limit is not None:
            return logbook_of(mission).newest(limit)
        raise HTTPException(422, "Ask for a day, a limit or a start")

    @app.post(
        "/logbook/notes",
        status_code=201,
        responses={422: {"description": "Empty, or correcting an entry that isn't a note"}},
    )
    def add_note(note: NewNote, mission: Mission = LIVE) -> LogbookEntry:
        """Save a note; a saved note is never changed, only followed by a correction."""
        try:
            return of(mission, writing=True).logbook.add_note(
                note.text, of(mission, writing=True).now(), note.corrects
            )
        except NotANote as error:
            raise HTTPException(422, str(error)) from error

    def with_reading(mission: str, run: Run) -> Run:
        """Add what the current Telemetry check sees now, read from Yamcs for this answer."""
        current = run.current
        step = run.steps[current.index] if current is not None else None
        if current is None or step is None or step.kind != "check":
            return run
        newest = of(mission).yamcs.received_value(step.parameter)
        return run.model_copy(update={"reading": read_check(step, newest, current.opened_at)})

    @app.get("/scenarios")
    def list_scenarios() -> list[ListedScenario]:
        """Return every Scenario file by title, or its problem if it can't be run."""
        last_ends = scenario_runs.last_ends()
        return [
            ListedScenario(
                id=scenario.id,
                title=scenario.title,
                version=scenario.version,
                purpose=scenario.purpose,
                length_hours=scenario.length_hours,
                faults=scenario.faults,
                starts_at=scenario.start.epoch if scenario.start else None,
                problem=scenario.problem,
                last_run_ended_at=last_ends.get(scenario.id),
            )
            for scenario in scenarios.values()
        ]

    @app.post(
        "/scenario-runs",
        status_code=201,
        responses={
            404: {"description": "No such Scenario"},
            409: {"description": "A run is in progress, or the Scenario can't be run"},
            503: {"description": "A Scenario service didn't answer; nothing started"},
        },
    )
    def start_scenario_run(request: NewScenarioRun) -> ScenarioRun:
        """Start a run of a Scenario from its file's start, or from the Live Mission's state."""
        scenario = scenarios.get(request.scenario_id)
        if scenario is None:
            raise HTTPException(404, f"There is no Scenario {request.scenario_id}")
        if scenario.problem is not None:
            raise HTTPException(409, f"Can't be run: {scenario.problem}")
        if request.start == "live":
            shown, start = live_start(now(), yamcs, flight_dynamics)
            if start is None:
                raise HTTPException(409, f"Can't start from the Live Mission: {shown.problem}")
            scenario = scenario.model_copy(update={"start": start})
        try:
            return runner.start(scenario, request.start)
        except RunInProgress as in_progress:
            raise HTTPException(409, str(in_progress)) from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.get("/debriefs")
    def list_debriefs(scenario: str | None = None) -> list[DebriefRun]:
        """Return every run, newest first, as S14 lists it; only `scenario`'s when given."""
        signed = reflections.signed()
        return [listed(run, signed=run.id in signed) for run in scenario_runs.every(scenario)]

    @app.get(
        "/debriefs/{run_id}",
        responses={
            404: {"description": "No such run"},
            409: {"description": "The run is still going: its truth stays hidden"},
        },
    )
    def read_debrief(run_id: int) -> Debrief:
        """Return an ended run's debrief: the run and every one of its Faults."""
        run = scenario_runs.get(run_id)
        if run is None:
            raise HTTPException(404, f"There is no run {run_id}")
        if run.ended_at is None:
            raise HTTPException(409, "The run is still going. Its debrief opens when it ends.")
        unmeasured = any(
            fault.measured_at is None and run.clock_end and fault.onset_at <= run.clock_end
            for fault in scenario_runs.faults(run.id)
        )
        # The Scenario's archive is the run's until the next run starts and clears it.
        newest = scenario_runs.newest()
        if unmeasured and newest is not None and newest.id == run.id:
            measure_run(run)
        faults = scenario_runs.faults(run.id)
        signed = reflections.signed()
        reflection = signed.get(run.id)
        earlier = [
            (each, scenario_runs.faults(each.id))
            for each in scenario_runs.every(run.scenario_id)
            if each.id < run.id and each.id in signed
        ]
        return Debrief(
            comparison=comparison(run, earlier, faults),
            run=listed(run, signed=reflection is not None),
            reflection=reflection,
            faults=debrief_faults(run, faults),
            timeline=timeline(
                run,
                faults,
                scenario_runs.actions(run.id),
                Logbook(pool, str(run.id)).since(run.clock_start),
            ),
        )

    @app.post(
        "/debriefs/{run_id}/sign",
        responses={
            404: {"description": "No such run"},
            409: {"description": "Signed already, or the run is still going"},
        },
    )
    def sign_debrief(run_id: int, request: NewReflection) -> Reflection:
        """Sign an ended run's debrief with both answers; it never changes afterwards."""
        run = scenario_runs.get(run_id)
        if run is None:
            raise HTTPException(404, f"There is no run {run_id}")
        if run.ended_at is None:
            raise HTTPException(409, "The run is still going. Its debrief opens when it ends.")
        try:
            return reflections.sign(
                run_id, request.went_well, request.do_differently, datetime.now(UTC)
            )
        except AlreadySigned:
            raise HTTPException(409, "The debrief is signed already. It never changes.") from None

    @app.get("/scenario-runs/live-start")
    def read_live_start() -> LiveStart:
        """Return what a run from the Live Mission's state would start from, with each time."""
        return live_start(now(), yamcs, flight_dynamics)[0]

    @app.get("/scenario-runs/active")
    def read_active_scenario_run() -> ScenarioRun | None:
        """Return the run in progress, or null between runs."""
        return scenario_runs.active()

    @app.get("/scenario-runs/newest")
    def read_newest_scenario_run() -> ScenarioRun | EndedRun | None:
        """Return the run that started last, with its Faults once it has ended; null before any."""
        return with_truth(scenario_runs.newest())

    @app.put(
        "/scenario-runs/active/clock",
        responses={
            404: {"description": "No run is active"},
            503: {"description": "The run's Simulator or Yamcs didn't answer"},
        },
    )
    def set_scenario_clock(change: ClockChange) -> ScenarioRun:
        """Pause, resume or change the run's speed; Yamcs's time follows, and it is recorded."""
        try:
            return runner.set_clock(speed=change.speed, paused=change.paused)
        except NoRun:
            raise HTTPException(404, "No run is active") from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.post(
        "/scenario-runs/active/faults",
        status_code=201,
        responses={
            404: {"description": "No run is active"},
            503: {"description": "The run's Simulator didn't take it; nothing is recorded"},
        },
    )
    def inject_fault(request: NewFault) -> RunFault:
        """Bring a Fault into the run now, known in advance; it is recorded with its onset."""
        try:
            return runner.inject(request.fault.model_dump())
        except NoRun:
            raise HTTPException(404, "No run is active") from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.post(
        "/scenario-runs/active/faults/{fault_id}/clear",
        responses={
            404: {"description": "No run is active"},
            409: {"description": "Not an injected Fault in force"},
            503: {"description": "The run's Simulator didn't answer; nothing changed"},
        },
    )
    def clear_fault(fault_id: int) -> RunFault:
        """End an injected Fault now; a drawn one lasts until the run ends."""
        try:
            return runner.clear(fault_id)
        except NoRun:
            raise HTTPException(404, "No run is active") from None
        except NotInjected:
            raise HTTPException(409, "Only an injected Fault in force can be cleared") from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.get("/scenario-runs/active/faults")
    def list_faults() -> RunFaults:
        """Return the run's injected Faults, and its drawn ones once revealed; none between runs."""
        active = scenario_runs.active()
        if active is None:
            return RunFaults(revealed=False, faults=[])
        revealed = scenario_runs.revealed(active.id)
        faults = scenario_runs.faults(active.id)
        return RunFaults(
            revealed=revealed,
            faults=[each for each in faults if revealed or each.source == "injected"],
        )

    @app.post(
        "/scenario-runs/active/reveal",
        responses={
            404: {"description": "No run is active"},
            409: {"description": "Revealed already"},
            503: {"description": "The run's clock can't be read; nothing is recorded"},
        },
    )
    def reveal() -> RunFaults:
        """Show the run's drawn Faults; the Reveal is recorded and they count as known."""
        try:
            return RunFaults(revealed=True, faults=runner.reveal())
        except NoRun:
            raise HTTPException(404, "No run is active") from None
        except AlreadyRevealed:
            raise HTTPException(409, "The run's Faults are revealed already") from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.post("/scenario-runs/active/end", responses={404: {"description": "No run is active"}})
    def end_scenario_run() -> ScenarioRun | EndedRun:
        """End the run in progress, at the Instructor's word; the answer carries its Faults."""
        try:
            return with_truth(runner.end("instructor"))
        except NoRun:
            raise HTTPException(404, "No run is active") from None

    @app.get("/procedures")
    def list_procedures(mission: Mission = LIVE) -> list[ListedProcedure]:
        """Return every Procedure file by title, with its newest run, or its problem if broken."""
        last = of(mission).runs.last_runs()
        return [
            ListedProcedure(**procedure.model_dump(), last_run=last.get(procedure.id))
            for procedure in procedures.values()
        ]

    @app.post(
        "/procedures/{procedure_id}/runs",
        status_code=201,
        responses={
            404: {"description": "No such Procedure"},
            409: {"description": "Another run is active"},
            422: {"description": "The Procedure can't be run"},
        },
    )
    def start_run(procedure_id: str, mission: Mission = LIVE) -> Run:
        """Start a run on the Procedure's first step; only one run is active at a time."""
        procedure = procedures.get(procedure_id)
        if procedure is None:
            raise HTTPException(404, f"There is no Procedure {procedure_id}")
        try:
            return with_reading(
                mission,
                of(mission, writing=True).runs.start(procedure, of(mission, writing=True).now()),
            )
        except RunActive as error:
            raise HTTPException(409, str(error)) from error
        except CantBeRun as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/runs/active")
    def active_run(mission: Mission = LIVE) -> Run | None:
        """Return the active run on its current step, or null."""
        run = of(mission).runs.active()
        return None if run is None else with_reading(mission, run)

    @app.get("/runs")
    def list_runs(
        limit: Annotated[int, Query(ge=1, le=RUNS_AT_MOST)] = 20, mission: Mission = LIVE
    ) -> list[RunSummary]:
        """Return the newest runs, newest first."""
        return of(mission).runs.newest(limit)

    @app.get("/runs/{run_id}", responses={404: {"description": "No such run"}})
    def read_run(run_id: int, mission: Mission = LIVE) -> Run:
        """Return one run's record."""
        try:
            return with_reading(mission, of(mission).runs.get(run_id))
        except RunNotFound as error:
            raise HTTPException(404, str(error)) from error

    @app.post(
        "/runs/{run_id}/steps/{index}/sign-off",
        responses={
            404: {"description": "No such run"},
            409: {"description": "Not the current step, or it can't be signed off yet"},
        },
    )
    def sign_off(run_id: int, index: int, request: SignOff, mission: Mission = LIVE) -> Run:
        """Sign off the current step and open the next; the last one completes the run.

        A Telemetry check records PASS or FAIL with the value read now. With no value received
        since it opened, it is refused unless `fail` says to record FAIL.
        """
        with _refusals():
            run = of(mission, writing=True).runs.get(run_id)
            current = current_step(run, index)
            step = run.steps[index]
            at = of(mission, writing=True).now()
            if step.kind == "check":
                reading = read_check(
                    step, of(mission).yamcs.received_value(step.parameter), current.opened_at
                )
                if reading.outcome is None and not request.fail:
                    opened = current.opened_at.strftime("%H:%M:%S")
                    raise NotReady(f"No value received after {opened} UTC yet")
                done = of(mission, writing=True).runs.finish_step(
                    run_id, index, at, reading.outcome or "FAIL", value=reading.value
                )
            elif step.kind == "command":
                outcome, verification = command_verdict(mission, current)
                done = of(mission, writing=True).runs.finish_step(
                    run_id, index, at, outcome, command_outcome=verification
                )
            else:
                done = of(mission, writing=True).runs.finish_step(run_id, index, at, "SIGNED OFF")
            return with_reading(mission, done)

    def command_verdict(mission: str, current: StepRecord) -> tuple[StepOutcome, str]:
        """How a sent Command's verification ended, as Yamcs's command history says now.

        Raises NotReady before the Command is sent, while it is on its way, or if Yamcs can't
        be read.
        """
        if current.command_id is None:
            raise NotReady("Send the Command first")
        # Yamcs files a Command by when it was issued, just after the step opened.
        records = of(mission).yamcs.commands_since(current.opened_at - COMMAND_LOOK_BACK)
        if records is None:
            raise NotReady("Yamcs can't be read, so the Command's verification is unknown")
        record = next((each for each in records if each.id == current.command_id), None)
        if record is None or record.outcome is None:
            raise NotReady("The Command's verification hasn't ended yet")
        return ("SIGNED OFF" if record.outcome == "COMPLETED" else "FAILED"), record.outcome

    @app.put(
        "/runs/{run_id}/steps/{index}/command",
        responses={
            404: {"description": "No such run"},
            409: {"description": "Not the current Command step, or it sent another Command"},
        },
    )
    def record_command(
        run_id: int, index: int, request: SentCommand, mission: Mission = LIVE
    ) -> Run:
        """Record the Command the step sent, which the browser sends through Yamcs as on S5."""
        with _refusals():
            return of(mission, writing=True).runs.record_command(run_id, index, request.command_id)

    @app.post(
        "/runs/{run_id}/steps/{index}/skip",
        responses={404: {"description": "No such run"}, 409: {"description": "Not current"}},
    )
    def skip(run_id: int, index: int, request: WithReason, mission: Mission = LIVE) -> Run:
        """Skip the current step with a reason and open the next."""
        with _refusals():
            return with_reading(
                mission,
                of(mission, writing=True).runs.finish_step(
                    run_id, index, of(mission, writing=True).now(), "SKIPPED", reason=request.reason
                ),
            )

    @app.post(
        "/runs/{run_id}/abort",
        responses={404: {"description": "No such run"}, 409: {"description": "It has ended"}},
    )
    def abort(run_id: int, request: WithReason, mission: Mission = LIVE) -> Run:
        """End the run ABORTED, with a reason."""
        with _refusals():
            return of(mission, writing=True).runs.abort(
                run_id, of(mission, writing=True).now(), request.reason
            )

    @app.get("/replay-weeks")
    def replay_week_summaries() -> list[WeekSummary]:
        """Return each ESA week with marks or a Reveal, oldest first."""
        return replay_weeks.summaries()

    @app.get("/replay-weeks/{week}")
    def replay_week(week: date) -> ReplayWeek:
        """Return a week's marks, and when it was revealed."""
        return ReplayWeek(
            week_start=week,
            marks=replay_weeks.scored_marks(week),
            revealed=replay_weeks.revealed(week),
        )

    @app.post(
        "/replay-weeks/{week}/reveal",
        responses={
            409: {"description": "The week has been revealed already"},
            503: {"description": "The replay service gave no labels"},
        },
    )
    def reveal_week(week: date) -> ReplayWeek:
        """Reveal a week, once and for good: fetch ESA's labels, freeze the marks, and score."""
        if replay_weeks.revealed(week) is not None:
            raise HTTPException(409, f"The week of {week} has been revealed already")
        if replay_truth is None:
            raise HTTPException(503, "No replay service to give the labels")
        try:
            labels = replay_truth.labels(week)
            replay_weeks.reveal(week, labels, now())
        except TruthUnavailable as error:
            raise HTTPException(503, str(error)) from error
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error
        return ReplayWeek(
            week_start=week,
            marks=replay_weeks.scored_marks(week),
            revealed=replay_weeks.revealed(week),
        )

    @app.post(
        "/replay-weeks/{week}/marks",
        status_code=201,
        responses={409: {"description": "The week has been revealed"}},
    )
    def add_mark(week: date, request: MarkRequest) -> Mark:
        """Keep a mark on an ESA week, until its Reveal."""
        try:
            return replay_weeks.add(week, request, now())
        except MarkOutOfWeek as error:
            raise HTTPException(422, str(error)) from error
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error

    @app.put(
        "/replay-weeks/{week}/marks/{mark_id}",
        responses={404: {"description": "No such mark"}, 409: {"description": "Revealed"}},
    )
    def edit_mark(week: date, mark_id: int, request: MarkRequest) -> Mark:
        """Change a mark, until the week's Reveal."""
        try:
            return replay_weeks.edit(week, mark_id, request, now())
        except MarkOutOfWeek as error:
            raise HTTPException(422, str(error)) from error
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error
        except NoSuchMark as error:
            raise HTTPException(404, str(error)) from error

    @app.delete(
        "/replay-weeks/{week}/marks/{mark_id}",
        status_code=204,
        responses={404: {"description": "No such mark"}, 409: {"description": "Revealed"}},
    )
    def remove_mark(week: date, mark_id: int) -> None:
        """Remove a mark, until the week's Reveal."""
        try:
            replay_weeks.remove(week, mark_id)
        except WeekRevealed as error:
            raise HTTPException(409, str(error)) from error
        except NoSuchMark as error:
            raise HTTPException(404, str(error)) from error

    @app.get("/handovers/draft-start")
    def handover_draft_start() -> DraftStart:
        """When the next draft starts: where the last handover ended, or 24 hours ago."""
        return DraftStart(covers_from=handovers.draft_start(now()))

    @app.post(
        "/handovers",
        status_code=201,
        responses={
            409: {"description": "Another handover was signed since the draft began"},
            422: {"description": "No summary, or a report of the wrong shape"},
        },
    )
    def sign_handover(request: NewHandover) -> Handover:
        """Sign a handover; it is kept as signed, and the Logbook records it."""
        if request.covers_to <= request.covers_from:
            raise HTTPException(422, "A handover covers a time after its start")
        try:
            return handovers.sign(
                request.covers_from, request.covers_to, request.report, request.summary, now()
            )
        except DraftOutOfDate as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/handovers")
    def list_handovers(
        limit: Annotated[int, Query(ge=1, le=HANDOVERS_AT_MOST)] = 20,
    ) -> list[Handover]:
        """Return the newest handovers, newest first."""
        return handovers.newest(limit)

    @app.get("/handovers/unread")
    def unread_handover() -> Handover | None:
        """Return the newest handover while it is unread, for S8's card; null otherwise."""
        return handovers.unread()

    @app.get("/handovers/{handover_id}", responses={404: {"description": "No such handover"}})
    def read_handover(handover_id: int) -> Handover:
        """Return one handover, as signed."""
        try:
            return handovers.get(handover_id)
        except HandoverNotFound as error:
            raise HTTPException(404, str(error)) from error

    @app.post("/handovers/{handover_id}/read", responses={404: {"description": "No such handover"}})
    def mark_handover_read(handover_id: int) -> Handover:
        """Mark a handover read, so S8 stops showing it; doing it again changes nothing."""
        try:
            return handovers.mark_read(handover_id, now())
        except HandoverNotFound as error:
            raise HTTPException(404, str(error)) from error

    @app.get("/images")
    def list_images(mission: Mission = LIVE) -> list[CataloguedImage]:
        """Return the mission's Image catalogue, newest first."""
        views = sentinel_views.of_mission(mission)
        return [
            CataloguedImage(
                **image.model_dump(exclude=set(Image.model_computed_fields)),
                sentinel_view=views.get(image.number),
            )
            for image in Images(pool, mission).all()
        ]

    @app.get(
        "/images/{number}/sentinel-view",
        response_class=Response,
        responses={
            200: {"content": {"image/webp": {}}},
            404: {"description": "No View of this Image"},
        },
    )
    def read_sentinel_view(number: int, mission: Mission = LIVE) -> Response:
        """Return the picture of an Image's Sentinel-2 View."""
        picture = sentinel_views.picture(mission, number)
        if picture is None:
            raise HTTPException(404, f"Image {number} has no Sentinel-2 View")
        return Response(picture, media_type="image/webp")

    @app.get(
        "/ground-pictures/{level:int}/{row:int}/{column:int}",
        response_class=Response,
        responses={
            200: {"content": {"image/jpeg": {}}},
            404: {"description": "Not a tile of the map"},
            503: {"description": "Not kept, and NASA GIBS isn't answering"},
        },
    )
    async def read_ground_picture(level: int, row: int, column: int) -> Response:
        """Return one tile of NASA's Blue Marble, the ground under the imager."""
        tile = Tile(level, row, column)
        if not tile.on_the_map:
            raise HTTPException(404, "The map has no such tile")
        picture = None if ground_pictures is None else await ground_pictures.picture(tile)
        if picture is None:
            rests = timedelta() if ground_pictures is None else ground_pictures.rests_for()
            raise HTTPException(
                503,
                "NASA GIBS isn't answering.",
                headers={"Retry-After": str(math.ceil(rests.total_seconds()))},
            )
        return Response(
            picture,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @app.get("/file-downlinks")
    def list_file_downlinks(mission: Mission = LIVE) -> list[FileDownlink]:
        """Return the mission's File Downlinks of the last 7 days, newest first."""
        records = of(mission)
        since = records.now() - IMAGES_LOOK_BACK
        transfers = records.yamcs.file_transfers(since)
        if transfers is None:
            raise HTTPException(503, "Yamcs isn't responding.")
        return file_downlinks(
            of_mission(transfers, mission),
            records.yamcs.commands_since(since) or [],
            Images(pool, mission).all(),
        )

    @app.get("/payload-store")
    def read_payload_store(mission: Mission = LIVE) -> PayloadStore:
        """Return the mission's Payload Store, as its newest live Housekeeping gives it."""
        return payload_store(of(mission).yamcs, Images(pool, mission).newest_file_list_at())

    def imaging_plans(mission: str) -> ImagingPlans:
        """The mission's Draft, with its Commands and problems as of now, and its uplinked plans."""
        records = of(mission)
        now = records.now()
        draft, uplinked = ImagingPlanStore(pool, mission, records.model).plans(now)
        store = payload_store(records.yamcs, None)
        entries = records.yamcs.received_value("SCHEDULE_COUNT")
        opportunities = (
            None
            if records.flight_dynamics is None
            else records.flight_dynamics.imaging_opportunities()
        )
        free = (
            None
            if store.used_mb is None
            else store_bytes(records.model) - store.used_mb * 1_000_000
        )
        return ImagingPlans(
            draft=DraftPlan(
                **draft.model_dump(),
                total_bytes=sum(capture.size_bytes for capture in draft.captures),
                free_bytes=free,
                commands=plan_commands(list(draft.captures), draft.ending_adcs_mode),
                problems=plan_problems(
                    list(draft.captures),
                    now=now,
                    opportunities=opportunities,
                    free_bytes=free,
                    schedule_entries=(
                        None
                        if entries is None or isinstance(entries.value, str)
                        else int(entries.value)
                    ),
                    model=records.model,
                ),
            ),
            uplinked=uplinked,
        )

    @app.get("/imaging-plans")
    def list_imaging_plans(mission: Mission = LIVE) -> ImagingPlans:
        """Return the mission's Draft, with its Commands and problems, and its uplinked plans."""
        return imaging_plans(mission)

    @app.post(
        "/imaging-plans/draft/captures",
        status_code=201,
        responses={
            404: {"description": "No such opportunity"},
            409: {"description": "The spacecraft carries no imager"},
            503: {"description": "No FD"},
        },
    )
    def add_capture(request: NewCapture, mission: Mission = LIVE) -> ImagingPlans:
        """Add a capture of an Imaging Opportunity at its best moment to the Draft."""
        records = of(mission, writing=True)
        if not records.has_imager:
            raise HTTPException(409, "This spacecraft carries no imager.")
        source = records.flight_dynamics
        opportunities = None if source is None else source.imaging_opportunities()
        areas = None if source is None else source.areas_of_interest()
        if opportunities is None or areas is None:
            raise HTTPException(503, "Flight Dynamics isn't responding.")
        opportunity = next(
            (each for each in opportunities if each.id == request.opportunity_id), None
        )
        area = (
            None
            if opportunity is None
            else next((each for each in areas if each.id == opportunity.area_id), None)
        )
        if opportunity is None or area is None:
            raise HTTPException(404, "That Imaging Opportunity has ended or moved.")
        ImagingPlanStore(pool, mission).add_capture(records.now(), area, opportunity, request.bands)
        return imaging_plans(mission)

    @app.delete(
        "/imaging-plans/draft/captures/{capture_id}",
        responses={404: {"description": "Not in the Draft"}},
    )
    def remove_capture(capture_id: int, mission: Mission = LIVE) -> ImagingPlans:
        """Take a capture out of the Draft."""
        records = of(mission, writing=True)
        if not ImagingPlanStore(pool, mission).remove_capture(records.now(), capture_id):
            raise HTTPException(404, "The Draft has no such capture.")
        return imaging_plans(mission)

    @app.put("/imaging-plans/draft")
    def set_draft_ending(request: DraftEnding, mission: Mission = LIVE) -> ImagingPlans:
        """Set the ADCS mode the Draft ends in."""
        records = of(mission, writing=True)
        ImagingPlanStore(pool, mission).set_ending(records.now(), request.ending_adcs_mode)
        return imaging_plans(mission)

    @app.post(
        "/imaging-plans/draft/uplinked",
        responses={409: {"description": "The ids don't match the Draft's Commands"}},
    )
    def record_uplink(request: UplinkedCommands, mission: Mission = LIVE) -> ImagingPlans:
        """Record the Draft's Commands as sent, by their Yamcs ids; a new empty Draft follows."""
        records = of(mission, writing=True)
        commands = imaging_plans(mission).draft.commands
        if not commands or len(commands) != len(request.command_ids):
            raise HTTPException(409, f"The Draft has {len(commands)} Commands to record.")
        ImagingPlanStore(pool, mission).uplink(records.now(), commands, request.command_ids)
        return imaging_plans(mission)

    @app.get("/anomalies")
    def list_anomalies(mission: MissionOrFleet = LIVE) -> list[AnomalySummary]:
        """Return every Anomaly: OPEN and INVESTIGATING first, then CLOSED."""
        if mission == FLEET:
            return Anomalies(pool, reads=known_fleet.live_missions()).all()
        return of(mission).anomalies.all()

    @app.post("/anomalies", status_code=201, responses={422: {"description": "A bad view"}})
    def open_anomaly(request: NewAnomaly, mission: Mission = LIVE) -> Anomaly:
        """Open an Anomaly, OPEN, with any first links and views; the Logbook records it."""
        views = [checked_view(view) for view in request.views]
        return of(mission, writing=True).anomalies.open(
            request.title,
            request.description.strip(),
            of(mission, writing=True).now(),
            request.links,
            views,
        )

    @app.get("/anomalies/{number}", responses={404: {"description": "No such Anomaly"}})
    def read_anomaly(number: int, mission: Mission = LIVE) -> Anomaly:
        """Return one Anomaly with its views, links and history."""
        with _anomaly_refusals():
            return of(mission).anomalies.get(number)

    @app.patch(
        "/anomalies/{number}",
        responses={404: {"description": "No such Anomaly"}, 409: {"description": "CLOSED"}},
    )
    def edit_anomaly(number: int, request: AnomalyEdit, mission: Mission = LIVE) -> Anomaly:
        """Change the title or description, unless the Anomaly is CLOSED."""
        description = None if request.description is None else request.description.strip()
        with _anomaly_refusals():
            return of(mission, writing=True).anomalies.edit(
                number, request.title, description, of(mission, writing=True).now()
            )

    @app.post(
        "/anomalies/{number}/state",
        responses={
            404: {"description": "No such Anomaly"},
            409: {"description": "A change the rules refuse"},
            422: {"description": "CLOSED without a resolution"},
        },
    )
    def change_anomaly_state(
        number: int, request: StateRequest, mission: Mission = LIVE
    ) -> Anomaly:
        """Start investigating, close with a resolution, or reopen; the Logbook records it."""
        with _anomaly_refusals():
            return of(mission, writing=True).anomalies.change_state(
                number, request.state, request.resolution, of(mission, writing=True).now()
            )

    @app.post(
        "/anomalies/{number}/views",
        responses={404: {"description": "No such Anomaly"}, 422: {"description": "A bad view"}},
    )
    def add_anomaly_view(number: int, request: NewView, mission: Mission = LIVE) -> Anomaly:
        """Save a Telemetry view: a parameter over a time range."""
        view = checked_view(request)
        with _anomaly_refusals():
            return of(mission, writing=True).anomalies.add_view(
                number, view, of(mission, writing=True).now()
            )

    @app.post("/anomalies/{number}/links", responses={404: {"description": "No such Anomaly"}})
    def add_anomaly_link(number: int, request: NewLink, mission: Mission = LIVE) -> Anomaly:
        """Link an alarm, a Logbook entry or a run; the same link again changes nothing."""
        with _anomaly_refusals():
            return of(mission, writing=True).anomalies.add_link(
                number, request, of(mission, writing=True).now()
            )

    return app


@contextmanager
def _anomaly_refusals() -> Generator[None]:
    """Answer a missing Anomaly with 404, a refused change with 409, and no resolution with 422."""
    try:
        yield
    except AnomalyNotFound as error:
        raise HTTPException(404, str(error)) from error
    except ChangeRefused as error:
        raise HTTPException(409, str(error)) from error
    except NeedsResolution as error:
        raise HTTPException(422, str(error)) from error


@contextmanager
def _refusals() -> Generator[None]:
    """Answer a missing run with 404 and a change to a step that isn't current with 409."""
    try:
        yield
    except RunNotFound as error:
        raise HTTPException(404, str(error)) from error
    except (NotTheCurrentStep, NotReady, CommandAlreadySent) as error:
        raise HTTPException(409, str(error)) from error


def _names(spacecraft_database: Path) -> MdbNames:
    """Read the spacecraft database's names; with none, every Procedure says what it lacks."""
    try:
        return read_mdb_names(spacecraft_database)
    except OSError, ElementTree.ParseError:
        logger.exception("The spacecraft database can't be read from %s", spacecraft_database)
        return MdbNames(parameters={}, commands={})


STATIONS_URL = os.environ.get("THRAX_STATIONS_URL", "http://stations:8003")
FLIGHT_DYNAMICS_URL = os.environ.get("THRAX_FLIGHT_DYNAMICS_URL", "http://flight_dynamics:8002")
YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://yamcs:8090/yamcs")


def _services_of(spacecraft: FleetSpacecraft) -> SpacecraftServices:
    return SpacecraftServices(
        stations=StationsClient(f"{STATIONS_URL}/{spacecraft.norad_id}"),
        flight_dynamics=FlightDynamicsClient(f"{FLIGHT_DYNAMICS_URL}/{spacecraft.norad_id}"),
        yamcs=YamcsClient(YAMCS_URL, instance=spacecraft.yamcs_instance),
    )


app = create_app(
    database_url=os.environ.get("THRAX_DATABASE_URL", ""),
    stations=StationsClient(f"{STATIONS_URL}/{BALKAN_2}"),
    replay_truth=ReplayTruthClient(os.environ.get("THRAX_REPLAY_URL", "http://replay:8005")),
    flight_dynamics=FlightDynamicsClient(f"{FLIGHT_DYNAMICS_URL}/{BALKAN_2}"),
    yamcs=YamcsClient(YAMCS_URL),
    cloud_cover=OpenMeteoClient(os.environ.get("THRAX_OPEN_METEO_URL", OPEN_METEO_URL)),
    scene_search=EarthSearchClient(os.environ.get("THRAX_EARTH_SEARCH_URL", EARTH_SEARCH_URL)),
    scenario_yamcs=YamcsClient(
        YAMCS_URL,
        instance=SCENARIO_YAMCS_INSTANCE,
    ),
    scenario_stations=StationsClient(
        os.environ.get("THRAX_SCENARIO_STATIONS_URL", "http://scenario-stations:8003")
    ),
    scenario_flight_dynamics=FlightDynamicsClient(
        os.environ.get("THRAX_SCENARIO_FLIGHT_DYNAMICS_URL", "http://scenario-fd:8002")
    ),
    scenario_services=ScenarioServiceSet(
        simulator=ScenarioSimulator(
            os.environ.get("THRAX_SCENARIO_SIM_URL", "http://scenario-sim:8001")
        ),
        ground=ScenarioGround(
            os.environ.get("THRAX_SCENARIO_FLIGHT_DYNAMICS_URL", "http://scenario-fd:8002"),
            os.environ.get("THRAX_SCENARIO_STATIONS_URL", "http://scenario-stations:8003"),
        ),
        yamcs=ScenarioYamcs(YAMCS_URL),
    ),
    fleet=FleetClient(FLIGHT_DYNAMICS_URL),
    instances=YamcsInstances(YAMCS_URL),
    services_of=_services_of,
    station_choices=ChoicesClient(STATIONS_URL),
    ground_pictures=GroundPictures(
        Path(os.environ.get("THRAX_GROUND_PICTURES", "/var/lib/thrax/ground-pictures")),
        GibsClient(os.environ.get("THRAX_GIBS_URL", GIBS_URL)),
        lambda: datetime.now(UTC),
    ),
)
