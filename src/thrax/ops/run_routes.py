"""The HTTP endpoints of the Procedures and their runs: starting one, and working its steps."""

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from datetime import timedelta
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, StringConstraints

from thrax.made_by import Who
from thrax.ops.checks import read_check
from thrax.ops.logbook import LIVE
from thrax.ops.missions import Mission, Missions
from thrax.ops.procedures import Procedure
from thrax.ops.runs import (
    CantBeRun,
    CommandAlreadySent,
    NotReady,
    NotTheCurrentStep,
    Run,
    RunActive,
    RunNotFound,
    RunSummary,
    StepOutcome,
    StepRecord,
    current_step,
)

COMMAND_LOOK_BACK = timedelta(minutes=1)
RUNS_AT_MOST = 100

type Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ListedProcedure(Procedure):
    """A Procedure as S10 lists it, with its newest run, if it has one."""

    last_run: RunSummary | None


class SignOff(BaseModel):
    """Sign off the current step; `fail` fails a Telemetry check that has no fresh value."""

    fail: bool = False


class SentCommand(BaseModel):
    """The Command a Command step sent, by the id Yamcs gave it."""

    command_id: Annotated[str, StringConstraints(min_length=1)]


class WithReason(BaseModel):
    """Skip a step or abort a run, which always says why."""

    reason: Reason


def add_run_routes(
    app: FastAPI, *, missions: Missions, procedures: Mapping[str, Procedure]
) -> None:
    """Add the endpoints of `procedures`, by id, and of their runs in each of `missions`."""

    def with_reading(mission: str, run: Run) -> Run:
        """Add what the current Telemetry check sees now, read from Yamcs for this answer."""
        current = run.current
        step = run.steps[current.index] if current is not None else None
        if current is None or step is None or step.kind != "check":
            return run
        newest = missions.of(mission).yamcs.received_value(step.parameter)
        return run.model_copy(update={"reading": read_check(step, newest, current.opened_at)})

    @app.get("/procedures")
    def list_procedures(mission: Mission = LIVE) -> list[ListedProcedure]:
        """Return every Procedure file by title, with its newest run, or its problem if broken."""
        last = missions.of(mission).runs.last_runs()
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
    def start_run(procedure_id: str, by: Who, mission: Mission = LIVE) -> Run:
        """Start a run on the Procedure's first step; only one run is active at a time."""
        procedure = procedures.get(procedure_id)
        if procedure is None:
            raise HTTPException(404, f"There is no Procedure {procedure_id}")
        try:
            return with_reading(
                mission,
                missions.of(mission, writing=True).runs.start(
                    procedure, missions.of(mission, writing=True).now(), by=by
                ),
            )
        except RunActive as error:
            raise HTTPException(409, str(error)) from error
        except CantBeRun as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/runs/active")
    def active_run(mission: Mission = LIVE) -> Run | None:
        """Return the active run on its current step, or null."""
        run = missions.of(mission).runs.active()
        return None if run is None else with_reading(mission, run)

    @app.get("/runs")
    def list_runs(
        limit: Annotated[int, Query(ge=1, le=RUNS_AT_MOST)] = 20, mission: Mission = LIVE
    ) -> list[RunSummary]:
        """Return the newest runs, newest first."""
        return missions.of(mission).runs.newest(limit)

    @app.get("/runs/{run_id}", responses={404: {"description": "No such run"}})
    def read_run(run_id: int, mission: Mission = LIVE) -> Run:
        """Return one run's record."""
        try:
            return with_reading(mission, missions.of(mission).runs.get(run_id))
        except RunNotFound as error:
            raise HTTPException(404, str(error)) from error

    @app.post(
        "/runs/{run_id}/steps/{index}/sign-off",
        responses={
            404: {"description": "No such run"},
            409: {"description": "Not the current step, or it can't be signed off yet"},
        },
    )
    def sign_off(
        run_id: int, index: int, request: SignOff, by: Who, mission: Mission = LIVE
    ) -> Run:
        """Sign off the current step and open the next; the last one completes the run.

        A Telemetry check records PASS or FAIL with the value read now. With no value received
        since it opened, it is refused unless `fail` says to record FAIL.
        """
        with _refusals():
            run = missions.of(mission, writing=True).runs.get(run_id)
            current = current_step(run, index)
            step = run.steps[index]
            at = missions.of(mission, writing=True).now()
            if step.kind == "check":
                reading = read_check(
                    step,
                    missions.of(mission).yamcs.received_value(step.parameter),
                    current.opened_at,
                )
                if reading.outcome is None and not request.fail:
                    opened = current.opened_at.strftime("%H:%M:%S")
                    raise NotReady(f"No value received after {opened} UTC yet")
                done = missions.of(mission, writing=True).runs.finish_step(
                    run_id, index, at, reading.outcome or "FAIL", by=by, value=reading.value
                )
            elif step.kind == "command":
                outcome, verification = command_verdict(mission, current)
                done = missions.of(mission, writing=True).runs.finish_step(
                    run_id, index, at, outcome, by=by, command_outcome=verification
                )
            else:
                done = missions.of(mission, writing=True).runs.finish_step(
                    run_id, index, at, "SIGNED OFF", by=by
                )
            return with_reading(mission, done)

    def command_verdict(mission: str, current: StepRecord) -> tuple[StepOutcome, str]:
        """How a sent Command's verification ended, as Yamcs's command history says now.

        Raises NotReady before the Command is sent, while it is on its way, or if Yamcs can't
        be read.
        """
        if current.command_id is None:
            raise NotReady("Send the Command first")
        # Yamcs files a Command by when it was issued, just after the step opened.
        records = missions.of(mission).yamcs.commands_since(current.opened_at - COMMAND_LOOK_BACK)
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
            return missions.of(mission, writing=True).runs.record_command(
                run_id, index, request.command_id
            )

    @app.post(
        "/runs/{run_id}/steps/{index}/skip",
        responses={404: {"description": "No such run"}, 409: {"description": "Not current"}},
    )
    def skip(run_id: int, index: int, request: WithReason, by: Who, mission: Mission = LIVE) -> Run:
        """Skip the current step with a reason and open the next."""
        with _refusals():
            return with_reading(
                mission,
                missions.of(mission, writing=True).runs.finish_step(
                    run_id,
                    index,
                    missions.of(mission, writing=True).now(),
                    "SKIPPED",
                    by=by,
                    reason=request.reason,
                ),
            )

    @app.post(
        "/runs/{run_id}/abort",
        responses={404: {"description": "No such run"}, 409: {"description": "It has ended"}},
    )
    def abort(run_id: int, request: WithReason, by: Who, mission: Mission = LIVE) -> Run:
        """End the run ABORTED, with a reason."""
        with _refusals():
            return missions.of(mission, writing=True).runs.abort(
                run_id, missions.of(mission, writing=True).now(), request.reason, by=by
            )


@contextmanager
def _refusals() -> Generator[None]:
    """Answer a missing run with 404 and a change to a step that isn't current with 409."""
    try:
        yield
    except RunNotFound as error:
        raise HTTPException(404, str(error)) from error
    except (NotTheCurrentStep, NotReady, CommandAlreadySent) as error:
        raise HTTPException(409, str(error)) from error
