"""The Logbook's Command entries: one per Command, once its Command verification has ended."""

from collections.abc import Callable
from datetime import datetime, timedelta

from thrax.ops.logbook import AutomaticEntry, Logbook
from thrax.ops.yamcs_changes import YamcsChanges
from thrax.ops.yamcs_client import CommandRecord, YamcsSource, queued_by

LOOK_BACK = timedelta(hours=24)
"""How far back each check reads: a Command still on its way after a day isn't coming back."""

LOST_AFTER = timedelta(minutes=1)
"""How long a queued Command may be missing from the queue before it counts as lost: longer
than a release takes, so one being released isn't mistaken for lost."""


def _text(record: CommandRecord) -> str:
    command = " ".join([record.name, *record.arguments])
    outcome = f"{record.outcome}: {record.message}" if record.message else record.outcome
    text = f"{command} · {outcome}"
    return f"{text} · Automatic Pass" if record.from_automatic_pass else text


class CommandWatcher:
    """Writes a Command's entry once its verification ends, timed at when it went up.

    Whether it came from S5, the Onboard Schedule's insert, or Yamcs's web interface, Yamcs's
    command history has it. A Command still on its way waits for a later check.
    """

    def __init__(
        self,
        yamcs: YamcsSource,
        logbook: Logbook,
        now: Callable[[], datetime],
        changes: YamcsChanges,
    ) -> None:
        """Read `yamcs` and write to `logbook`; `now` sets how far back each check reads.

        `changes` says who took a Command out of the queue.
        """
        self._yamcs = yamcs
        self._logbook = logbook
        self._changes = changes
        self._now = now

    def check(self) -> None:
        """Write the entry of each Command that has finished and has none yet.

        A Command left queued but gone from the queue was lost when Yamcs restarted, which is how
        the Commanding screen's history reads it too.
        """
        now = self._now()
        records = self._yamcs.commands_since(now - LOOK_BACK) or []
        held = (
            self._yamcs.held_command_ids()
            if any(record.waiting_in_queue for record in records)
            else set()
        )
        for record in records:
            if (
                record.waiting_in_queue
                and held is not None
                and record.id not in held
                and now - record.sent_at > LOST_AFTER
            ):
                record = record.model_copy(
                    update={"outcome": "REMOVED", "message": "lost when Yamcs restarted"}
                )
            if record.outcome is None:
                continue
            by = queued_by(record.origin)
            if record.outcome == "REMOVED":
                by = self._changes.who_removed(record.id)
            self._logbook.add_automatic(
                AutomaticEntry(
                    at=record.sent_at,
                    kind="command",
                    text=_text(record),
                    subject_kind="command",
                    subject_id=record.id,
                    source_key=f"command:{record.id}",
                    by=by,
                )
            )
