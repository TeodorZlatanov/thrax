"""Debriefs (D24, F39): each run's truth beside what the Operator did, read once the run ends.

The truth stays with `ops` while a run is going: a debrief is only for a run that has ended.
"""

from datetime import UTC, datetime
from typing import Literal

import psycopg
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.made_by import MadeBy
from thrax.ops.anomalies import Anomalies
from thrax.ops.debrief_times import AlarmSeen, AnomalySeen, LinkSeen, Sample, Times, measure
from thrax.ops.logbook import Logbook, LogbookEntry
from thrax.ops.made_by_columns import kept, made_by
from thrax.ops.procedures import TelemetryCheck
from thrax.ops.scenario_runs import EndedBy, RunAction, RunFault, ScenarioRun
from thrax.ops.scenarios import fault_words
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


class Opens(BaseModel):
    """The record a timeline row opens: an Anomaly, a Procedure run, or a Logbook entry."""

    kind: Literal["anomaly", "run", "entry"]
    id: str
    """The Anomaly's number, the run's id, or the entry's `day/id`."""


class TimelineRow(BaseModel):
    """One moment of the run, on the Scenario clock: the truth's, or the Operator's."""

    at: datetime
    side: Literal["truth", "operator"]
    text: str
    opens: Opens | None
    by: MadeBy | None = None
    """Who did it, when a person did."""


class Reflection(BaseModel):
    """The Operator's signed reflection on a run."""

    went_well: str
    do_differently: str
    signed_at: datetime
    by: MadeBy | None
    """Who signed it."""


class ComparedFault(BaseModel):
    """One Fault's place in a compared attempt: its times, or a different Fault drawn there."""

    label: str
    same: bool
    """Whether this attempt drew the same kind of Fault as the debrief's run, at this place."""
    detect_after_s: float | None
    diagnose_after_s: float | None
    recover_after_s: float | None


class Attempt(BaseModel):
    """One attempt at the Scenario, for Compare."""

    run_id: int
    started_at: datetime
    faults: list[ComparedFault]


class Debrief(BaseModel):
    """One run's debrief."""

    run: DebriefRun
    faults: list[DebriefFault]
    timeline: list[TimelineRow]
    reflection: Reflection | None
    comparison: list[Attempt]
    """This run, then the same Scenario's earlier signed runs, newest first; empty with none."""


class AlreadySigned(Exception):
    """The debrief was signed already; it never changes."""


class Reflections:
    """The signed reflections in PostgreSQL; the database refuses any change to one."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Keep reflections in the database behind `pool`."""
        self._pool = pool

    def signed(self) -> dict[int, Reflection]:
        """Return every signed reflection, by run."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                f"SELECT run_id, went_well, do_differently, signed_at, {made_by()} FROM debrief"
            ).fetchall()
        return {
            run_id: Reflection(went_well=well, do_differently=differently, signed_at=at, by=by)
            for run_id, well, differently, at, by in rows
        }

    def sign(
        self, run_id: int, went_well: str, do_differently: str, at: datetime, *, by: MadeBy | None
    ) -> Reflection:
        """Sign run `run_id`'s debrief; raises AlreadySigned for a second time."""
        try:
            with self._pool.connection() as connection:
                connection.execute(
                    "INSERT INTO debrief (run_id, went_well, do_differently, signed_at, "
                    "by_account, by_role) VALUES (%s, %s, %s, %s, %s, %s)",
                    (run_id, went_well, do_differently, at, *kept(by)),
                )
        except psycopg.errors.UniqueViolation:
            raise AlreadySigned from None
        return Reflection(went_well=went_well, do_differently=do_differently, signed_at=at, by=by)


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


_OPERATOR_KINDS = frozenset({"anomaly", "procedure", "command", "note"})


def _action_text(kind: str, detail: dict) -> str:
    match kind:
        case "clock":
            return (
                "Clock paused" if detail.get("paused") else f"Clock at {detail.get('speed')} times"
            )
        case "inject":
            return f"Injected: {fault_words(detail)}"
        case "clear":
            return "Cleared an injected Fault"
        case "reveal":
            return "Revealed the drawn Faults"
        case _:
            return "Run ended"


def _opens(entry: LogbookEntry) -> Opens:
    if entry.kind == "anomaly" and entry.subject_kind == "anomaly" and entry.subject_id:
        return Opens(kind="anomaly", id=entry.subject_id)
    if entry.kind == "procedure" and entry.subject_kind == "run" and entry.subject_id:
        return Opens(kind="run", id=entry.subject_id)
    return Opens(kind="entry", id=f"{entry.at.astimezone(UTC).date().isoformat()}/{entry.id}")


def timeline(
    run: ScenarioRun,
    faults: list[RunFault],
    actions: list[RunAction],
    entries: list[LogbookEntry],
) -> list[TimelineRow]:
    """Return the run by Scenario time: the truth beside the Operator's actions.

    The truth is Faults coming and going and the Instructor's actions; the Operator's are
    acknowledgements, Anomalies, Procedure runs, Commands and notes. Pass and Mode entries are
    left out: they are the spacecraft's doing, not the Operator's. A drawn Fault the run ended
    before never came, so it isn't on the timeline.
    """
    end = run.clock_end
    rows = [
        TimelineRow(
            at=fault.onset_at,
            side="truth",
            text=f"Fault: {fault_words(fault.fault)}",
            opens=None,
        )
        for fault in faults
        if end is None or fault.onset_at <= end
    ]
    rows += [
        TimelineRow(
            at=fault.cleared_at,
            side="truth",
            text=f"Cleared: {fault_words(fault.fault)}",
            opens=None,
        )
        for fault in faults
        if fault.cleared_at is not None
    ]
    rows += [
        TimelineRow(
            at=each.scenario_at,
            side="truth",
            text=_action_text(each.action, each.detail),
            opens=None,
            by=each.by,
        )
        for each in actions
    ]
    rows += [
        TimelineRow(at=entry.at, side="operator", text=entry.text, opens=_opens(entry), by=entry.by)
        for entry in entries
        if entry.kind in _OPERATOR_KINDS
        or (entry.kind == "alarm" and " acknowledged · " in entry.text)
    ]
    return sorted(rows, key=lambda row: (row.at, row.side != "truth"))


def comparison(
    run: ScenarioRun, earlier: list[tuple[ScenarioRun, list[RunFault]]], faults: list[RunFault]
) -> list[Attempt]:
    """Return this run beside the same Scenario's `earlier` signed runs, matched by Fault kind.

    Drawn Faults compare place by place, in the order the Scenario file lists them, which is the
    order they were drawn in: an attempt that drew a different kind there, from a choice, shows
    "different Fault" instead of times. Injected Faults were the Instructor's, not the
    Scenario's, so they don't compare. With no earlier signed run, there is nothing to compare.
    """
    if not earlier:
        return []

    def drawn(its_faults: list[RunFault]) -> list[RunFault]:
        return sorted(
            (fault for fault in its_faults if fault.source == "drawn"), key=lambda each: each.id
        )

    kinds = [fault.fault["kind"] for fault in drawn(faults)]

    def attempt(each: ScenarioRun, its_faults: list[RunFault]) -> Attempt:
        compared = []
        for place, fault in enumerate(drawn(its_faults)):
            same = place < len(kinds) and fault.fault["kind"] == kinds[place]
            compared.append(
                ComparedFault(
                    label=fault_words(fault.fault) if same else "different Fault",
                    same=same,
                    detect_after_s=fault.detect_after_s if same else None,
                    diagnose_after_s=fault.diagnose_after_s if same else None,
                    recover_after_s=fault.recover_after_s if same else None,
                )
            )
        return Attempt(run_id=each.id, started_at=each.started_at, faults=compared)

    return [attempt(run, faults)] + [attempt(each, its) for each, its in earlier]
