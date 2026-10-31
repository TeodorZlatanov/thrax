"""The debrief's measured times (F39), from a run's records: pure, so its rules test alone.

Each time runs from a Fault's onset on the Scenario clock, and nothing after the run's end counts:

- to detect: the first acknowledgement of an alarm raised at or after the onset, or the first
  Anomaly opened at or after it, whichever is earlier. An alarm left unacknowledged doesn't count:
  detection is the Operator noticing.
- to diagnose: the first link, on any Anomaly, to an alarm raised or a Logbook entry written at
  or after the onset; a link made as the Anomaly opened counts at the opening.
- to recover: the first archived sample generated at or after the onset that passes the Fault's
  "recovered when" check, live or dumped alike, so a recovery between Passes is timed when it
  happened.

When Faults overlap, the same evidence counts for each: the records can't say which Fault the
Operator was answering.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from thrax.ops.checks import passes
from thrax.ops.procedures import TelemetryCheck


@dataclass(frozen=True)
class AlarmSeen:
    """An alarm of the run, as its Yamcs instance archived it."""

    name: str
    triggered_at: datetime
    acknowledged_at: datetime | None


@dataclass(frozen=True)
class LinkSeen:
    """One link on an Anomaly: its kind, its target as S12 keeps it, and when it was added."""

    kind: str
    target: str
    """`name@triggeredAt` for an alarm, `day/id` for a Logbook entry."""
    added_at: datetime


@dataclass(frozen=True)
class AnomalySeen:
    """One of the run's Anomalies: when it was opened, and its links."""

    opened_at: datetime
    links: list[LinkSeen]


@dataclass(frozen=True)
class Sample:
    """An archived value of the recovery check's parameter, by its generation time, as text."""

    at: datetime
    value: str


@dataclass(frozen=True)
class Times:
    """A Fault's measured times, in Scenario seconds from its onset; None when never reached."""

    detect_s: float | None
    diagnose_s: float | None
    recover_s: float | None


def _earliest(moments: Iterable[datetime], onset: datetime, end: datetime) -> float | None:
    counted = [moment for moment in moments if onset <= moment <= end]
    return (min(counted) - onset).total_seconds() if counted else None


def _alarm_time(target: str) -> datetime | None:
    _, _, raised = target.rpartition("@")
    try:
        return datetime.fromisoformat(raised)
    except ValueError:
        return None


def _value(text: str) -> float | str:
    try:
        return float(text)
    except ValueError:
        return text


def measure(
    *,
    onset: datetime,
    check: TelemetryCheck | None,
    alarms: list[AlarmSeen],
    anomalies: list[AnomalySeen],
    entries: dict[str, datetime],
    samples: list[Sample],
    end: datetime,
) -> Times:
    """Measure one Fault's times from the run's records; `entries` maps `day/id` to times."""
    detections = [
        alarm.acknowledged_at
        for alarm in alarms
        if alarm.acknowledged_at is not None and alarm.triggered_at >= onset
    ]
    detections += [anomaly.opened_at for anomaly in anomalies]
    diagnoses = []
    for anomaly in anomalies:
        for link in anomaly.links:
            linked = (
                _alarm_time(link.target)
                if link.kind == "alarm"
                else entries.get(link.target)
                if link.kind == "entry"
                else None
            )
            if linked is not None and linked >= onset:
                diagnoses.append(max(link.added_at, anomaly.opened_at))
    recoveries = (
        []
        if check is None
        else [sample.at for sample in samples if passes(check, _value(sample.value))]
    )
    return Times(
        detect_s=_earliest(detections, onset, end),
        diagnose_s=_earliest(diagnoses, onset, end),
        recover_s=_earliest(recoveries, onset, end),
    )
