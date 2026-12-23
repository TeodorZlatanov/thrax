"""The HTTP endpoints of the debriefs: each ended Scenario run's, and signing it."""

from collections.abc import Callable
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.made_by import Who
from thrax.ops.debriefs import (
    AlreadySigned,
    Debrief,
    DebriefRun,
    Reflection,
    Reflections,
    comparison,
    debrief_faults,
    listed,
    timeline,
)
from thrax.ops.logbook import Logbook
from thrax.ops.request_fields import Text
from thrax.ops.scenario_runs import ScenarioRun, ScenarioRuns


class NewReflection(BaseModel):
    """The Operator's reflection: what went well, and what they would do differently."""

    went_well: Text
    do_differently: Text


def add_debrief_routes(
    app: FastAPI,
    *,
    pool: ConnectionPool,
    scenario_runs: ScenarioRuns,
    reflections: Reflections,
    measure_run: Callable[[ScenarioRun], None],
) -> None:
    """Add the endpoints of the debriefs of `scenario_runs` to `app`.

    `measure_run` measures an ended run whose times are still missing, while its archive lasts.
    """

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
    def sign_debrief(run_id: int, request: NewReflection, by: Who) -> Reflection:
        """Sign an ended run's debrief with both answers; it never changes afterwards."""
        run = scenario_runs.get(run_id)
        if run is None:
            raise HTTPException(404, f"There is no run {run_id}")
        if run.ended_at is None:
            raise HTTPException(409, "The run is still going. Its debrief opens when it ends.")
        try:
            return reflections.sign(
                run_id, request.went_well, request.do_differently, datetime.now(UTC), by=by
            )
        except AlreadySigned:
            raise HTTPException(409, "The debrief is signed already. It never changes.") from None
