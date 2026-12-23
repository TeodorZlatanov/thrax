"""The Logbook's alarm entries: one when an alarm is raised, one when it is acknowledged."""

from collections.abc import Callable
from datetime import datetime, timedelta

from thrax.made_by import MadeBy
from thrax.ops.logbook import AutomaticEntry, Logbook
from thrax.ops.yamcs_changes import YamcsChanges
from thrax.ops.yamcs_client import ActiveAlarm, AlarmRecord, YamcsSource

LOOK_BACK = timedelta(days=7)
"""How far back each check reads, by when the alarm was raised: a Dump can bring down samples
days old, and S9's history covers the same 7 days."""


def _identity(record: AlarmRecord) -> str:
    """Yamcs's identity for one alarm: its parameter, when it was raised, and its number."""
    return f"{record.name}:{record.triggered_at.isoformat()}:{record.seq_num}"


def raised_entry(record: AlarmRecord) -> AutomaticEntry:
    """The entry for an alarm raised: "ALARM raised · BAT_SOC 18.2", at the sample's time."""
    raised = f"{record.label} {record.value}" if record.value is not None else record.label
    text = f"{record.level} raised · {raised}"
    return AutomaticEntry(
        at=record.triggered_at,
        kind="alarm",
        text=f"{text} · in a Dump" if record.dumped else text,
        subject_kind="alarm",
        subject_id=_identity(record),
        source_key=f"alarm-raised:{_identity(record)}",
    )


def acknowledged_entry(
    record: AlarmRecord, acknowledged_at: datetime, by: MadeBy | None
) -> AutomaticEntry:
    """The entry for an acknowledgement, with its comment: "ALARM acknowledged · BAT_SOC · …"."""
    text = f"{record.level} acknowledged · {record.label}"
    return AutomaticEntry(
        at=acknowledged_at,
        kind="alarm",
        text=f"{text} · {record.comment}" if record.comment else text,
        subject_kind="alarm",
        subject_id=_identity(record),
        source_key=f"alarm-acknowledged:{_identity(record)}",
        by=by,
    )


def _length(duration: timedelta) -> str:
    minutes = round(duration / timedelta(minutes=1))
    return f"{minutes // 60} h" if minutes >= 60 and minutes % 60 == 0 else f"{minutes} min"


def shelved_entry(
    alarm: ActiveAlarm,
    record: AlarmRecord | None,
    duration: timedelta | None,
    *,
    change: int,
    at: datetime,
    by: MadeBy | None,
) -> AutomaticEntry:
    """The entry for a shelve, "ALARM shelved · BAT_SOC · for 2 h", or with no `duration` its end.

    `record` is the alarm in Yamcs's archive, None when it can't be read; `change` is the id of
    who did it, among the changes made in Yamcs. Yamcs's archive keeps no shelve.
    """
    level = "WARN" if record is None else record.level
    label = alarm.name.rsplit("/", 1)[-1] if record is None else record.label
    done = "unshelved" if duration is None else "shelved"
    text = f"{level} {done} · {label}"
    return AutomaticEntry(
        at=at,
        kind="alarm",
        text=text if duration is None else f"{text} · for {_length(duration)}",
        subject_kind="alarm",
        subject_id=alarm.name if record is None else _identity(record),
        source_key=f"alarm-{done}:{change}",
        by=by,
    )


class AlarmWatcher:
    """Writes each alarm raised and each acknowledgement, whichever screen acknowledged it.

    Yamcs's archive records alarms from live and dumped Telemetry and from the ops events alike,
    and acknowledgements made in Thrax or in Yamcs's own web interface.
    """

    def __init__(
        self,
        yamcs: YamcsSource,
        logbook: Logbook,
        now: Callable[[], datetime],
        changes: YamcsChanges,
    ) -> None:
        """Read `yamcs` and write to `logbook`; `now` sets how far back each check reads.

        `changes` says who acknowledged an alarm.
        """
        self._yamcs = yamcs
        self._logbook = logbook
        self._changes = changes
        self._now = now

    def check(self) -> None:
        """Write the entries Yamcs's archive has that the Logbook hasn't."""
        for record in self._yamcs.alarms_since(self._now() - LOOK_BACK) or []:
            self._logbook.add_automatic(raised_entry(record))
            if record.acknowledged_at is not None:
                self._logbook.add_automatic(
                    acknowledged_entry(
                        record, record.acknowledged_at, self._changes.who_acknowledged(record)
                    )
                )
