"""The Logbook (D16): the mission's time-ordered record, written once and never changed."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from psycopg import Connection
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.made_by import MadeBy
from thrax.ops.made_by_columns import kept, made_by

type EntryKind = Literal[
    "pass", "command", "mode", "alarm", "procedure", "anomaly", "handover", "note"
]

NEWEST_AT_MOST = 50
"""The most entries one read of the newest returns."""

SINCE_AT_MOST = 1000
"""The most entries one read from a time returns: far more than a shift's notes."""


class LogbookEntry(BaseModel):
    """One Logbook entry: when it happened, its kind, its line, and what it is about."""

    id: int
    at: datetime
    kind: EntryKind
    text: str
    subject_kind: str | None
    """What `subject_id` names: a station, Command, parameter, alarm, run or Anomaly."""
    subject_id: str | None
    corrects_entry_id: int | None
    """For a correction note, the note it corrects."""
    mission: str
    """Whose it is: a spacecraft's Live Mission, or a Scenario run."""
    by: MadeBy | None
    """Who did what it records; None for what Thrax or a spacecraft did, and before accounts."""


LIVE = "live"
"""BALKAN-2-SIM's Live Mission; another spacecraft's is `live-` and its catalogue number, and a
Scenario run's is its id as text."""


class AutomaticEntry(BaseModel):
    """An entry the ops service writes from what it watches; `source_key` makes it written once."""

    at: datetime
    kind: EntryKind
    text: str
    subject_kind: str
    subject_id: str
    source_key: str
    mission: str = LIVE
    """`live`, or the Scenario run whose watchers wrote it."""
    by: MadeBy | None = None
    """Who did what it records, when a person did."""


class NotANote(Exception):
    """A correction named an entry that isn't a note, or doesn't exist."""


_COLUMNS = f"id, at, kind, text, subject_kind, subject_id, corrects_entry_id, mission, {made_by()}"


class Logbook:
    """One mission's Logbook in PostgreSQL: entries are only added, the database refuses more."""

    def __init__(
        self, pool: ConnectionPool, mission: str = LIVE, *, reads: Sequence[str] | None = None
    ) -> None:
        """Read and write `mission`'s entries through `pool`, whose database is at head.

        With `reads`, it reads those missions' entries together, as one shift's Logbook does.
        """
        self._pool = pool
        self._mission = mission
        self._reads = [mission] if reads is None else list(reads)

    def add_note(
        self, text: str, at: datetime, corrects: int | None = None, *, by: MadeBy | None
    ) -> LogbookEntry:
        """Save the Operator's note at `at`; `corrects` is the id of a note it puts right."""
        with self._pool.connection() as connection:
            if corrects is not None:
                corrected = connection.execute(
                    "SELECT kind FROM logbook_entry WHERE id = %s AND mission = %s",
                    (corrects, self._mission),
                ).fetchone()
                if corrected is None or corrected[0] != "note":
                    raise NotANote(f"entry {corrects} isn't a note")
            with connection.cursor(row_factory=class_row(LogbookEntry)) as cursor:
                cursor.execute(
                    "INSERT INTO logbook_entry (at, kind, text, corrects_entry_id, mission, "
                    "by_account, by_role) "
                    f"VALUES (%s, 'note', %s, %s, %s, %s, %s) RETURNING {_COLUMNS}",
                    (at, text, corrects, self._mission, *kept(by)),
                )
                entry = cursor.fetchone()
        assert entry is not None
        return entry

    def add_automatic(self, entry: AutomaticEntry) -> bool:
        """Write `entry` in this mission unless its source key exists; say if it was written."""
        with self._pool.connection() as connection:
            return write_automatic(connection, entry.model_copy(update={"mission": self._mission}))

    def on_day(self, day: date, kinds: frozenset[str] | None = None) -> list[LogbookEntry]:
        """Return a UTC day's entries, newest first, only of `kinds` when given."""
        start = datetime.combine(day, time(), UTC)
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(LogbookEntry)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM logbook_entry "
                "WHERE mission = ANY(%s) AND at >= %s AND at < %s "
                "AND (%s::text[] IS NULL OR kind = ANY(%s)) "
                "ORDER BY at DESC, id DESC",
                (self._reads, start, start + timedelta(days=1), _kinds(kinds), _kinds(kinds)),
            )
            return cursor.fetchall()

    def since(self, start: datetime, kinds: frozenset[str] | None = None) -> list[LogbookEntry]:
        """Return the entries from `start` on, oldest first, only of `kinds` when given.

        A handover reads its range this way, so it may span more than one UTC day.
        """
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(LogbookEntry)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM logbook_entry "
                "WHERE mission = ANY(%s) AND at >= %s AND (%s::text[] IS NULL OR kind = ANY(%s)) "
                "ORDER BY at, id LIMIT %s",
                (self._reads, start, _kinds(kinds), _kinds(kinds), SINCE_AT_MOST),
            )
            return cursor.fetchall()

    def newest(self, limit: int) -> list[LogbookEntry]:
        """Return the newest `limit` entries across all days, newest first."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(LogbookEntry)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM logbook_entry WHERE mission = ANY(%s) "
                "ORDER BY at DESC, id DESC LIMIT %s",
                (self._reads, limit),
            )
            return cursor.fetchall()


def write_automatic(connection: Connection, entry: AutomaticEntry) -> bool:
    """Write `entry` in `connection`'s transaction unless its source key exists; say if it was.

    A run's source keys carry its mission, so two runs of one Scenario, whose Passes and Commands
    fall at the same Scenario times, each get their entries.
    """
    source_key = (
        entry.source_key if entry.mission == LIVE else f"run-{entry.mission}:{entry.source_key}"
    )
    written = connection.execute(
        "INSERT INTO logbook_entry (at, kind, text, subject_kind, subject_id, source_key, mission, "
        "by_account, by_role) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source_key) DO NOTHING",
        (
            entry.at,
            entry.kind,
            entry.text,
            entry.subject_kind,
            entry.subject_id,
            source_key,
            entry.mission,
            *kept(entry.by),
        ),
    )
    return written.rowcount == 1


def _kinds(kinds: frozenset[str] | None) -> list[str] | None:
    return None if kinds is None else sorted(kinds)
