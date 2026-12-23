"""Handovers (D20): the signed end-of-shift reports, kept as signed and marked read once.

The browser drafts the report from what it already reads; `ops` checks its shape, stores it with
the summary, and makes sure each handover starts where the last one ended, so nothing falls
between two shifts.
"""

from datetime import datetime, timedelta

from psycopg.rows import class_row
from psycopg.types.json import Json
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict

from thrax.made_by import MadeBy
from thrax.ops.logbook import AutomaticEntry, write_automatic
from thrax.ops.made_by_columns import kept, made_by

FIRST_COVERS = timedelta(hours=24)
"""What the first handover covers, with no earlier one to start from."""


class _Item(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _OfSpacecraft(_Item):
    spacecraft: str = "BALKAN-2-SIM"
    """Whose it is; a handover from when only BALKAN-2-SIM flew doesn't say."""


class ReportedPass(_OfSpacecraft):
    """A Pass that ended in the handover's range."""

    station: str
    aos: datetime
    los: datetime
    frames_received: int
    frames_lost: int
    best_link_margin_db: float
    cut: bool


class ReportedAlarm(_OfSpacecraft):
    """An alarm still open when the report was drafted."""

    level: str
    subject: str
    raised_at: datetime
    state: str


class ReportedAnomaly(_OfSpacecraft):
    """An Anomaly still OPEN or INVESTIGATING."""

    number: int
    title: str
    state: str


class ReportedCommand(_OfSpacecraft):
    """A Command sent in the range, and how far it got."""

    command: str
    arguments: str
    sent_at: datetime
    stage: str


class QueuedCommand(_OfSpacecraft):
    """A Command still held for the next Pass."""

    command: str
    arguments: str


class ScheduledCommand(_OfSpacecraft):
    """An entry of the Onboard Schedule."""

    runs_at: datetime
    command: str
    arguments: str


class ReportedNote(_OfSpacecraft):
    """One of the Operator's notes in the range."""

    at: datetime
    text: str


class HandoverReport(_Item):
    """The report as drafted, section by section."""

    passes: list[ReportedPass]
    open_alarms: list[ReportedAlarm]
    open_anomalies: list[ReportedAnomaly]
    commands_sent: list[ReportedCommand]
    commands_queued: list[QueuedCommand]
    schedule: list[ScheduledCommand]
    notes: list[ReportedNote]


class Handover(BaseModel):
    """A signed handover."""

    id: int
    covers_from: datetime
    covers_to: datetime
    report: HandoverReport
    summary: str
    signed_at: datetime
    read_at: datetime | None
    by: MadeBy | None
    """Who signed it."""
    read_by: MadeBy | None
    """Who marked it read."""


class HandoverNotFound(Exception):
    """No handover has that id."""


class DraftOutOfDate(Exception):
    """Another handover was signed since the draft began, so it would cover the same time twice."""


class Handovers:
    """The handovers in PostgreSQL; the database refuses any change but marking one read."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def draft_start(self, now: datetime) -> datetime:
        """When the next draft starts: where the last handover ended, or 24 hours before `now`."""
        with self._pool.connection() as connection:
            row = connection.execute("SELECT max(covers_to) FROM handover").fetchone()
        last = row[0] if row else None
        return last if last is not None else now - FIRST_COVERS

    def sign(
        self,
        covers_from: datetime,
        covers_to: datetime,
        report: HandoverReport,
        summary: str,
        at: datetime,
        *,
        by: MadeBy | None,
    ) -> Handover:
        """Store a signed handover and log it; raises DraftOutOfDate if it doesn't follow on."""
        with self._pool.connection() as connection:
            # One signing at a time, so two tabs can't both follow on from the same handover.
            connection.execute("LOCK TABLE handover IN SHARE ROW EXCLUSIVE MODE")
            row = connection.execute("SELECT max(covers_to) FROM handover").fetchone()
            last = row[0] if row else None
            if last is not None and covers_from != last:
                raise DraftOutOfDate(
                    "Another handover was signed since this draft began; open Hand over again"
                )
            signed = connection.execute(
                "INSERT INTO handover (covers_from, covers_to, report, summary, signed_at, "
                "by_account, by_role) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    covers_from,
                    covers_to,
                    Json(report.model_dump(mode="json")),
                    summary,
                    at,
                    *kept(by),
                ),
            ).fetchone()
            assert signed is not None
            handover_id = signed[0]
            first_line = summary.splitlines()[0]
            write_automatic(
                connection,
                AutomaticEntry(
                    at=at,
                    kind="handover",
                    text=f"Handover signed · {first_line}",
                    subject_kind="handover",
                    subject_id=str(handover_id),
                    source_key=f"handover-signed:{handover_id}",
                    by=by,
                ),
            )
        return self.get(handover_id)

    def get(self, handover_id: int) -> Handover:
        """Return one handover; raises HandoverNotFound."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(Handover)) as cursor,
        ):
            cursor.execute(f"SELECT {_COLUMNS} FROM handover WHERE id = %s", (handover_id,))
            handover = cursor.fetchone()
        if handover is None:
            raise HandoverNotFound(f"There is no handover {handover_id}")
        return handover

    def newest(self, limit: int) -> list[Handover]:
        """Return the newest `limit` handovers, newest first."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(Handover)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM handover ORDER BY signed_at DESC, id DESC LIMIT %s",
                (limit,),
            )
            return cursor.fetchall()

    def unread(self) -> Handover | None:
        """Return the newest handover if it hasn't been marked read."""
        newest = self.newest(1)
        return newest[0] if newest and newest[0].read_at is None else None

    def mark_read(self, handover_id: int, at: datetime, *, by: MadeBy | None) -> Handover:
        """Mark a handover read; marking it again changes nothing. Raises HandoverNotFound."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE handover SET read_at = %s, read_by_account = %s, read_by_role = %s "
                "WHERE id = %s AND read_at IS NULL",
                (at, *kept(by), handover_id),
            )
        return self.get(handover_id)


_COLUMNS = (
    "id, covers_from, covers_to, report, summary, signed_at, read_at, "
    f"{made_by()}, {made_by('read_by')}"
)
