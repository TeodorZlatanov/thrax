"""Debriefs (D24, F39): each run's truth beside what the Operator did, read once the run ends.

The truth stays with `ops` while a run is going: a debrief is only for a run that has ended.
"""

from datetime import datetime

from pydantic import BaseModel

from thrax.ops.scenario_runs import EndedBy, RunFault, ScenarioRun


class DebriefRun(BaseModel):
    """A run as S14 lists it."""

    id: int
    scenario_id: str
    title: str
    version: int
    started_at: datetime
    ended_at: datetime | None
    clock_start: datetime
    clock_end: datetime | None
    ended_by: EndedBy | None
    signed: bool


class DebriefFault(RunFault):
    """A Fault as the debrief shows it, with whether it came before the run ended."""

    came: bool


class Debrief(BaseModel):
    """One run's debrief."""

    run: DebriefRun
    faults: list[DebriefFault]


def listed(run: ScenarioRun, *, signed: bool) -> DebriefRun:
    """Return `run` as S14 lists it."""
    return DebriefRun(
        id=run.id,
        scenario_id=run.scenario_id,
        title=run.scenario.title,
        version=run.scenario_version,
        started_at=run.started_at,
        ended_at=run.ended_at,
        clock_start=run.clock_start,
        clock_end=run.clock_end,
        ended_by=run.ended_by,
        signed=signed,
    )


def debrief_faults(run: ScenarioRun, faults: list[RunFault]) -> list[DebriefFault]:
    """Return the run's Faults, each marked with whether its onset came before the run's end."""
    end = run.clock_end
    return [
        DebriefFault(**fault.model_dump(), came=end is not None and fault.onset_at <= end)
        for fault in faults
    ]
