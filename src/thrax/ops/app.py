"""HTTP interface of the ops service: the Logbook and the Procedure runs, kept in PostgreSQL."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager, contextmanager, suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated
from xml.etree import ElementTree

from fastapi import FastAPI, HTTPException, Query
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field, StringConstraints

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
from thrax.ops.checks import read_check
from thrax.ops.command_entries import CommandWatcher
from thrax.ops.database import upgrade_schema
from thrax.ops.event_alarms import EventWatcher
from thrax.ops.flight_dynamics_client import FlightDynamicsClient, FlightDynamicsSource
from thrax.ops.handovers import (
    DraftOutOfDate,
    Handover,
    HandoverNotFound,
    HandoverReport,
    Handovers,
)
from thrax.ops.logbook import NEWEST_AT_MOST, EntryKind, Logbook, LogbookEntry, NotANote
from thrax.ops.mdb import MdbNames, read_mdb_names
from thrax.ops.mode_entries import ModeWatcher
from thrax.ops.pass_entries import PassWatcher
from thrax.ops.procedures import Procedure, load_procedures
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
from thrax.ops.scenario_runner import NoRun, NoScenarioServices, ScenarioRunner, ServicesDown
from thrax.ops.scenario_runs import RunInProgress, ScenarioRun, ScenarioRuns
from thrax.ops.scenario_services import (
    ScenarioGround,
    ScenarioServices,
    ScenarioServiceSet,
    ScenarioSimulator,
    ScenarioYamcs,
)
from thrax.ops.scenarios import load_scenarios
from thrax.ops.stations_client import StationsClient, StationsSource
from thrax.ops.yamcs_client import YamcsClient, YamcsSource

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


class NewScenarioRun(BaseModel):
    """Which Scenario to start."""

    scenario_id: str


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
    scenario_every_s: float = SCENARIO_EVERY_S,
    procedures_directory: Path = PROCEDURES_DIRECTORY,
    scenarios_directory: Path = SCENARIOS_DIRECTORY,
    spacecraft_database: Path = SPACECRAFT_DATABASE,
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

    It runs Scenarios on `scenario_services` (none: every start fails as if they were down), and
    looks at the active run's clock every `scenario_every_s`, ending it at its planned length or
    when its Simulator was restarted.

    It reads the Procedure files in `procedures_directory` and the Scenario files in
    `scenarios_directory` once, checking their Commands, parameters and settings against the XTCE
    file at `spacecraft_database`.
    """
    pool = ConnectionPool(database_url, open=False)
    logbook = Logbook(pool)
    passes = PassWatcher(stations, logbook)
    commands = CommandWatcher(yamcs, logbook, now)
    modes = ModeWatcher(yamcs, logbook, now)
    alarms = AlarmWatcher(yamcs, logbook, now)
    events = EventWatcher(stations, flight_dynamics, yamcs, now)
    runs = Runs(pool)
    anomalies = Anomalies(pool)
    handovers = Handovers(pool)
    names = _names(spacecraft_database)
    procedures = {
        procedure.id: procedure for procedure in load_procedures(procedures_directory, names)
    }
    scenarios = {scenario.id: scenario for scenario in load_scenarios(scenarios_directory, names)}
    scenario_runs = ScenarioRuns(pool)
    runner = ScenarioRunner(scenario_runs, scenario_services or NoScenarioServices())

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
        ]
        try:
            yield
        finally:
            for watcher in watchers:
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
            pool.close()

    app = FastAPI(title="Thrax ops", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report that the service is up."""
        return {"status": "ok"}

    @app.get("/logbook", responses={422: {"description": "No day, limit or start"}})
    def read_logbook(
        day: date | None = None,
        kind: Annotated[list[EntryKind] | None, Query()] = None,
        limit: Annotated[int | None, Query(ge=1, le=NEWEST_AT_MOST)] = None,
        since: datetime | None = None,
    ) -> list[LogbookEntry]:
        """Return a day's entries or the newest `limit`, newest first; or `since`, oldest first."""
        if day is not None:
            return logbook.on_day(day, frozenset(kind) if kind else None)
        if since is not None:
            return logbook.since(since, frozenset(kind) if kind else None)
        if limit is not None:
            return logbook.newest(limit)
        raise HTTPException(422, "Ask for a day, a limit or a start")

    @app.post(
        "/logbook/notes",
        status_code=201,
        responses={422: {"description": "Empty, or correcting an entry that isn't a note"}},
    )
    def add_note(note: NewNote) -> LogbookEntry:
        """Save a note; a saved note is never changed, only followed by a correction."""
        try:
            return logbook.add_note(note.text, now(), note.corrects)
        except NotANote as error:
            raise HTTPException(422, str(error)) from error

    def with_reading(run: Run) -> Run:
        """Add what the current Telemetry check sees now, read from Yamcs for this answer."""
        current = run.current
        step = run.steps[current.index] if current is not None else None
        if current is None or step is None or step.kind != "check":
            return run
        newest = yamcs.received_value(step.parameter)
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
        """Start a run of a Scenario from its file's start."""
        scenario = scenarios.get(request.scenario_id)
        if scenario is None:
            raise HTTPException(404, f"There is no Scenario {request.scenario_id}")
        if scenario.problem is not None:
            raise HTTPException(409, f"Can't be run: {scenario.problem}")
        try:
            return runner.start(scenario, "file")
        except RunInProgress as in_progress:
            raise HTTPException(409, str(in_progress)) from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.get("/scenario-runs/active")
    def read_active_scenario_run() -> ScenarioRun | None:
        """Return the run in progress, or null between runs."""
        return scenario_runs.active()

    @app.get("/scenario-runs/newest")
    def read_newest_scenario_run() -> ScenarioRun | None:
        """Return the run that started last, ended or not, or null before the first."""
        return scenario_runs.newest()

    @app.post("/scenario-runs/active/end", responses={404: {"description": "No run is active"}})
    def end_scenario_run() -> ScenarioRun:
        """End the run in progress, at the Instructor's word."""
        try:
            return runner.end("instructor")
        except NoRun:
            raise HTTPException(404, "No run is active") from None

    @app.get("/procedures")
    def list_procedures() -> list[ListedProcedure]:
        """Return every Procedure file by title, with its newest run, or its problem if broken."""
        last = runs.last_runs()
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
    def start_run(procedure_id: str) -> Run:
        """Start a run on the Procedure's first step; only one run is active at a time."""
        procedure = procedures.get(procedure_id)
        if procedure is None:
            raise HTTPException(404, f"There is no Procedure {procedure_id}")
        try:
            return with_reading(runs.start(procedure, now()))
        except RunActive as error:
            raise HTTPException(409, str(error)) from error
        except CantBeRun as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/runs/active")
    def active_run() -> Run | None:
        """Return the active run on its current step, or null."""
        run = runs.active()
        return None if run is None else with_reading(run)

    @app.get("/runs")
    def list_runs(limit: Annotated[int, Query(ge=1, le=RUNS_AT_MOST)] = 20) -> list[RunSummary]:
        """Return the newest runs, newest first."""
        return runs.newest(limit)

    @app.get("/runs/{run_id}", responses={404: {"description": "No such run"}})
    def read_run(run_id: int) -> Run:
        """Return one run's record."""
        try:
            return with_reading(runs.get(run_id))
        except RunNotFound as error:
            raise HTTPException(404, str(error)) from error

    @app.post(
        "/runs/{run_id}/steps/{index}/sign-off",
        responses={
            404: {"description": "No such run"},
            409: {"description": "Not the current step, or it can't be signed off yet"},
        },
    )
    def sign_off(run_id: int, index: int, request: SignOff) -> Run:
        """Sign off the current step and open the next; the last one completes the run.

        A Telemetry check records PASS or FAIL with the value read now. With no value received
        since it opened, it is refused unless `fail` says to record FAIL.
        """
        with _refusals():
            run = runs.get(run_id)
            current = current_step(run, index)
            step = run.steps[index]
            at = now()
            if step.kind == "check":
                reading = read_check(step, yamcs.received_value(step.parameter), current.opened_at)
                if reading.outcome is None and not request.fail:
                    opened = current.opened_at.strftime("%H:%M:%S")
                    raise NotReady(f"No value received after {opened} UTC yet")
                done = runs.finish_step(
                    run_id, index, at, reading.outcome or "FAIL", value=reading.value
                )
            elif step.kind == "command":
                outcome, verification = command_verdict(current)
                done = runs.finish_step(run_id, index, at, outcome, command_outcome=verification)
            else:
                done = runs.finish_step(run_id, index, at, "SIGNED OFF")
            return with_reading(done)

    def command_verdict(current: StepRecord) -> tuple[StepOutcome, str]:
        """How a sent Command's verification ended, as Yamcs's command history says now.

        Raises NotReady before the Command is sent, while it is on its way, or if Yamcs can't
        be read.
        """
        if current.command_id is None:
            raise NotReady("Send the Command first")
        # Yamcs files a Command by when it was issued, just after the step opened.
        records = yamcs.commands_since(current.opened_at - COMMAND_LOOK_BACK)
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
    def record_command(run_id: int, index: int, request: SentCommand) -> Run:
        """Record the Command the step sent, which the browser sends through Yamcs as on S5."""
        with _refusals():
            return runs.record_command(run_id, index, request.command_id)

    @app.post(
        "/runs/{run_id}/steps/{index}/skip",
        responses={404: {"description": "No such run"}, 409: {"description": "Not current"}},
    )
    def skip(run_id: int, index: int, request: WithReason) -> Run:
        """Skip the current step with a reason and open the next."""
        with _refusals():
            return with_reading(
                runs.finish_step(run_id, index, now(), "SKIPPED", reason=request.reason)
            )

    @app.post(
        "/runs/{run_id}/abort",
        responses={404: {"description": "No such run"}, 409: {"description": "It has ended"}},
    )
    def abort(run_id: int, request: WithReason) -> Run:
        """End the run ABORTED, with a reason."""
        with _refusals():
            return runs.abort(run_id, now(), request.reason)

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

    @app.get("/anomalies")
    def list_anomalies() -> list[AnomalySummary]:
        """Return every Anomaly: OPEN and INVESTIGATING first, then CLOSED."""
        return anomalies.all()

    @app.post("/anomalies", status_code=201, responses={422: {"description": "A bad view"}})
    def open_anomaly(request: NewAnomaly) -> Anomaly:
        """Open an Anomaly, OPEN, with any first links and views; the Logbook records it."""
        views = [checked_view(view) for view in request.views]
        return anomalies.open(
            request.title, request.description.strip(), now(), request.links, views
        )

    @app.get("/anomalies/{number}", responses={404: {"description": "No such Anomaly"}})
    def read_anomaly(number: int) -> Anomaly:
        """Return one Anomaly with its views, links and history."""
        with _anomaly_refusals():
            return anomalies.get(number)

    @app.patch(
        "/anomalies/{number}",
        responses={404: {"description": "No such Anomaly"}, 409: {"description": "CLOSED"}},
    )
    def edit_anomaly(number: int, request: AnomalyEdit) -> Anomaly:
        """Change the title or description, unless the Anomaly is CLOSED."""
        description = None if request.description is None else request.description.strip()
        with _anomaly_refusals():
            return anomalies.edit(number, request.title, description, now())

    @app.post(
        "/anomalies/{number}/state",
        responses={
            404: {"description": "No such Anomaly"},
            409: {"description": "A change the rules refuse"},
            422: {"description": "CLOSED without a resolution"},
        },
    )
    def change_anomaly_state(number: int, request: StateRequest) -> Anomaly:
        """Start investigating, close with a resolution, or reopen; the Logbook records it."""
        with _anomaly_refusals():
            return anomalies.change_state(number, request.state, request.resolution, now())

    @app.post(
        "/anomalies/{number}/views",
        responses={404: {"description": "No such Anomaly"}, 422: {"description": "A bad view"}},
    )
    def add_anomaly_view(number: int, request: NewView) -> Anomaly:
        """Save a Telemetry view: a parameter over a time range."""
        view = checked_view(request)
        with _anomaly_refusals():
            return anomalies.add_view(number, view, now())

    @app.post("/anomalies/{number}/links", responses={404: {"description": "No such Anomaly"}})
    def add_anomaly_link(number: int, request: NewLink) -> Anomaly:
        """Link an alarm, a Logbook entry or a run; the same link again changes nothing."""
        with _anomaly_refusals():
            return anomalies.add_link(number, request, now())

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


app = create_app(
    database_url=os.environ.get("THRAX_DATABASE_URL", ""),
    stations=StationsClient(os.environ.get("THRAX_STATIONS_URL", "http://stations:8003")),
    flight_dynamics=FlightDynamicsClient(
        os.environ.get("THRAX_FLIGHT_DYNAMICS_URL", "http://flight_dynamics:8002")
    ),
    yamcs=YamcsClient(os.environ.get("THRAX_YAMCS_URL", "http://yamcs:8090/yamcs")),
    scenario_services=ScenarioServiceSet(
        simulator=ScenarioSimulator(
            os.environ.get("THRAX_SCENARIO_SIM_URL", "http://scenario-sim:8001")
        ),
        ground=ScenarioGround(
            os.environ.get("THRAX_SCENARIO_FLIGHT_DYNAMICS_URL", "http://scenario-fd:8002"),
            os.environ.get("THRAX_SCENARIO_STATIONS_URL", "http://scenario-stations:8003"),
        ),
        yamcs=ScenarioYamcs(os.environ.get("THRAX_YAMCS_URL", "http://yamcs:8090/yamcs")),
    ),
)
