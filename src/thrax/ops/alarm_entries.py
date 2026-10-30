"""The Logbook's alarm entries: one when an alarm is raised, one when it is acknowledged."""

from collections.abc import Callable
from datetime import datetime, timedelta

from thrax.ops.logbook import AutomaticEntry, Logbook
from thrax.ops.yamcs_client import AlarmRecord, YamcsSource

LOOK_BACK = timedelta(days=7)
"""How far back each check reads, by when the alarm was raised: a Dump can bring down samples
days old, and S9's history covers the same 7 days."""


def _parameter(record: AlarmRecord) -> str:
    return record.name.rsplit("/", 1)[-1]


def _identity(record: AlarmRecord) -> str:
    """Yamcs's identity for one alarm: its parameter, when it was raised, and its number."""
    return f"{record.name}:{record.triggered_at.isoformat()}:{record.seq_num}"


def raised_entry(record: AlarmRecord) -> AutomaticEntry:
    """The entry for an alarm raised: "ALARM raised · BAT_SOC 18.2", at the sample's time."""
    text = f"{record.level} raised · {_parameter(record)} {record.value}"
    return AutomaticEntry(
        at=record.triggered_at,
        kind="alarm",
        text=f"{text} · in a Dump" if record.dumped else text,
        subject_kind="alarm",
        subject_id=_identity(record),
        source_key=f"alarm-raised:{_identity(record)}",
    )


def acknowledged_entry(record: AlarmRecord, acknowledged_at: datetime) -> AutomaticEntry:
    """The entry for an acknowledgement, with its comment: "ALARM acknowledged · BAT_SOC · …"."""
    text = f"{record.level} acknowledged · {_parameter(record)}"
    return AutomaticEntry(
        at=acknowledged_at,
        kind="alarm",
        text=f"{text} · {record.comment}" if record.comment else text,
        subject_kind="alarm",
        subject_id=_identity(record),
        source_key=f"alarm-acknowledged:{_identity(record)}",
    )


class AlarmWatcher:
    """Writes each alarm raised and each acknowledgement, whichever screen acknowledged it.

    Yamcs's archive records alarms from live and dumped Telemetry alike, and acknowledgements
    made in Thrax or in Yamcs's own web interface.
    """

    def __init__(self, yamcs: YamcsSource, logbook: Logbook, now: Callable[[], datetime]) -> None:
        """Read `yamcs` and write to `logbook`; `now` sets how far back each check reads."""
        self._yamcs = yamcs
        self._logbook = logbook
        self._now = now

    def check(self) -> None:
        """Write the entries Yamcs's archive has that the Logbook hasn't."""
        for record in self._yamcs.alarms_since(self._now() - LOOK_BACK) or []:
            self._logbook.add_automatic(raised_entry(record))
            if record.acknowledged_at is not None:
                self._logbook.add_automatic(acknowledged_entry(record, record.acknowledged_at))
