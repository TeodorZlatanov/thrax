"""Debriefs (D24, F39): each run's truth beside what the Operator did, read once the run ends.

The truth stays with `ops` while a run is going: a debrief is only for a run that has ended.
"""

from datetime import UTC, datetime

from pydantic import BaseModel

from thrax.ops.anomalies import Anomalies
from thrax.ops.debrief_times import AlarmSeen, AnomalySeen, LinkSeen, Sample, Times, measure
from thrax.ops.logbook import Logbook
from thrax.ops.procedures import TelemetryCheck
from thrax.ops.scenario_runs import EndedBy, RunFault, ScenarioRun
from thrax.ops.yamcs_client import YamcsSource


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


def measured(
    run: ScenarioRun,
    faults: list[RunFault],
    *,
    yamcs: YamcsSource,
    anomalies: Anomalies,
    logbook: Logbook,
) -> list[tuple[int, Times]] | None:
    """Measure each Fault of ended `run` that came; None if its Yamcs archive can't be read."""
    end = run.clock_end
    if end is None:
        return None
    alarms = yamcs.alarms_since(run.clock_start)
    if alarms is None:
        return None
    seen_alarms = [
        AlarmSeen(
            name=alarm.name, triggered_at=alarm.triggered_at, acknowledged_at=alarm.acknowledged_at
        )
        for alarm in alarms
    ]
    seen_anomalies = [
        AnomalySeen(
            opened_at=full.opened_at,
            links=[
                LinkSeen(kind=link.kind, target=link.target, added_at=link.added_at)
                for link in full.links
            ],
        )
        for full in (anomalies.get(summary.number) for summary in anomalies.all())
    ]
    entries = {
        f"{entry.at.astimezone(UTC).date().isoformat()}/{entry.id}": entry.at
        for entry in logbook.since(run.clock_start)
    }
    results = []
    for fault in faults:
        if fault.onset_at > end:
            continue
        check = (
            None
            if fault.recovered_when is None
            else TelemetryCheck.model_validate(fault.recovered_when)
        )
        samples: list[Sample] = []
        if check is not None:
            ranges = yamcs.value_ranges(check.parameter, fault.onset_at)
            if ranges is None:
                return None
            samples = [Sample(at=each.start, value=each.value) for each in ranges]
        results.append(
            (
                fault.id,
                measure(
                    onset=fault.onset_at,
                    check=check,
                    alarms=seen_alarms,
                    anomalies=seen_anomalies,
                    entries=entries,
                    samples=samples,
                    end=end,
                ),
            )
        )
    return results
