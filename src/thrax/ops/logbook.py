"""The Logbook (D16): the mission's time-ordered record, written once and never changed."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from psycopg import Connection
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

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


class AutomaticEntry(BaseModel):
    """An entry the ops service writes from what it watches; `source_key` makes it written once."""

    at: datetime
    kind: EntryKind
    text: str
    subject_kind: str
    subject_id: str
    source_key: str


class NotANote(Exception):
    """A correction named an entry that isn't a note, or doesn't exist."""


_COLUMNS = "id, at, kind, text, subject_kind, subject_id, corrects_entry_id"


class Logbook:
    """The Logbook in PostgreSQL. Entries are only ever added; the database refuses the rest."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def add_note(self, text: str, at: datetime, corrects: int | None = None) -> LogbookEntry:
        """Save the Operator's note at `at`; `corrects` is the id of a note it puts right."""
        with self._pool.connection() as connection:
            if corrects is not None:
                corrected = connection.execute(
                    "SELECT kind FROM logbook_entry WHERE id = %s", (corrects,)
                ).fetchone()
                if corrected is None or corrected[0] != "note":
                    raise NotANote(f"entry {corrects} isn't a note")
            with connection.cursor(row_factory=class_row(LogbookEntry)) as cursor:
                cursor.execute(
                    f"INSERT INTO logbook_entry (at, kind, text, corrects_entry_id) "
                    f"VALUES (%s, 'note', %s, %s) RETURNING {_COLUMNS}",
                    (at, text, corrects),
                )
                entry = cursor.fetchone()
        assert entry is not None
        return entry

    def add_automatic(self, entry: AutomaticEntry) -> bool:
        """Write `entry` unless one with its source key exists; return whether it was written."""
        with self._pool.connection() as connection:
            return write_automatic(connection, entry)

    def on_day(self, day: date, kinds: frozenset[str] | None = None) -> list[LogbookEntry]:
        """Return a UTC day's entries, newest first, only of `kinds` when given."""
        start = datetime.combine(day, time(), UTC)
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(LogbookEntry)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM logbook_entry "
                "WHERE at >= %s AND at < %s AND (%s::text[] IS NULL OR kind = ANY(%s)) "
                "ORDER BY at DESC, id DESC",
                (start, start + timedelta(days=1), _kinds(kinds), _kinds(kinds)),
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
                "WHERE at >= %s AND (%s::text[] IS NULL OR kind = ANY(%s)) "
                "ORDER BY at, id LIMIT %s",
                (start, _kinds(kinds), _kinds(kinds), SINCE_AT_MOST),
            )
            return cursor.fetchall()

    def newest(self, limit: int) -> list[LogbookEntry]:
        """Return the newest `limit` entries across all days, newest first."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(LogbookEntry)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM logbook_entry ORDER BY at DESC, id DESC LIMIT %s",
                (limit,),
            )
            return cursor.fetchall()


def write_automatic(connection: Connection, entry: AutomaticEntry) -> bool:
    """Write `entry` in `connection`'s transaction unless its source key exists; say if it was."""
    written = connection.execute(
        "INSERT INTO logbook_entry (at, kind, text, subject_kind, subject_id, source_key) "
        "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (source_key) DO NOTHING",
        (
            entry.at,
            entry.kind,
            entry.text,
            entry.subject_kind,
            entry.subject_id,
            entry.source_key,
        ),
    )
    return written.rowcount == 1


def _kinds(kinds: frozenset[str] | None) -> list[str] | None:
    return None if kinds is None else sorted(kinds)
