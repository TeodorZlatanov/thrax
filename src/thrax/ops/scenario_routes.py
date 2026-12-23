"""The HTTP endpoints of the Scenarios and the run in progress: its clock, its Faults, its end."""

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from thrax.made_by import Who
from thrax.ops.fault_kinds import FaultSettings
from thrax.ops.live_start import LiveStart
from thrax.ops.scenario_runner import (
    AlreadyRevealed,
    NoRun,
    NotInjected,
    ScenarioRunner,
    ServicesDown,
)
from thrax.ops.scenario_runs import RunFault, RunInProgress, ScenarioRun, ScenarioRuns
from thrax.ops.scenarios import Scenario, ScenarioStart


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


def add_scenario_routes(
    app: FastAPI,
    *,
    scenarios: Mapping[str, Scenario],
    scenario_runs: ScenarioRuns,
    runner: ScenarioRunner,
    from_live: Callable[[], tuple[LiveStart, ScenarioStart | None]],
) -> None:
    """Add the endpoints of `scenarios`, by id, and of the runs `runner` flies to `app`.

    `from_live` reads the Live Mission's state as it is now, with the start it gives a run; no
    start if a run can't begin from it.
    """

    def with_truth[Run: ScenarioRun | None](run: Run) -> Run | EndedRun:
        """Add an ended run's Faults; a run still going keeps its truth to itself."""
        if run is None or run.ended_at is None:
            return run
        return EndedRun(**run.model_dump(), faults=scenario_runs.faults(run.id))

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
    def start_scenario_run(request: NewScenarioRun, by: Who) -> ScenarioRun:
        """Start a run of a Scenario from its file's start, or from the Live Mission's state."""
        scenario = scenarios.get(request.scenario_id)
        if scenario is None:
            raise HTTPException(404, f"There is no Scenario {request.scenario_id}")
        if scenario.problem is not None:
            raise HTTPException(409, f"Can't be run: {scenario.problem}")
        if request.start == "live":
            shown, start = from_live()
            if start is None:
                raise HTTPException(409, f"Can't start from the Live Mission: {shown.problem}")
            scenario = scenario.model_copy(update={"start": start})
        try:
            return runner.start(scenario, request.start, by=by)
        except RunInProgress as in_progress:
            raise HTTPException(409, str(in_progress)) from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.get("/scenario-runs/live-start")
    def read_live_start() -> LiveStart:
        """Return what a run from the Live Mission's state would start from, with each time."""
        return from_live()[0]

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
    def set_scenario_clock(change: ClockChange, by: Who) -> ScenarioRun:
        """Pause, resume or change the run's speed; Yamcs's time follows, and it is recorded."""
        try:
            return runner.set_clock(speed=change.speed, paused=change.paused, by=by)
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
    def inject_fault(request: NewFault, by: Who) -> RunFault:
        """Bring a Fault into the run now, known in advance; it is recorded with its onset."""
        try:
            return runner.inject(request.fault.model_dump(), by=by)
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
    def clear_fault(fault_id: int, by: Who) -> RunFault:
        """End an injected Fault now; a drawn one lasts until the run ends."""
        try:
            return runner.clear(fault_id, by=by)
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
    def reveal(by: Who) -> RunFaults:
        """Show the run's drawn Faults; the Reveal is recorded and they count as known."""
        try:
            return RunFaults(revealed=True, faults=runner.reveal(by=by))
        except NoRun:
            raise HTTPException(404, "No run is active") from None
        except AlreadyRevealed:
            raise HTTPException(409, "The run's Faults are revealed already") from None
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None

    @app.post("/scenario-runs/active/end", responses={404: {"description": "No run is active"}})
    def end_scenario_run(by: Who) -> ScenarioRun | EndedRun:
        """End the run in progress, at the Instructor's word; the answer carries its Faults."""
        try:
            return with_truth(runner.end("instructor", by=by))
        except NoRun:
            raise HTTPException(404, "No run is active") from None
