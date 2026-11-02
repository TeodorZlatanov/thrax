"""Replay marks and reveals (D36): what the Operator marked in each ESA week, until its Reveal.

A week's record starts with its first mark. Marks change freely until the week is revealed; after
that nothing changes them. The records belong to no mission: a Replay is practice, not flying.
"""

from datetime import UTC, date, datetime, time, timedelta

from psycopg import Connection
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict, Field

WEEK = timedelta(days=7)


class WeekRevealed(Exception):
    """The week has been revealed, so its marks can't change."""


class MarkOutOfWeek(Exception):
    """A mark must lie inside its week and last longer than nothing; the message says how."""


class NoSuchMark(Exception):
    """No mark has that id in that week."""


class MarkRequest(BaseModel):
    """A mark as the Operator draws it: an interval, a channel or any, and a note."""

    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime
    channel: int | None = Field(default=None, ge=1, le=100)
    note: str = Field(default="", max_length=2000)


class Mark(BaseModel):
    """A kept mark."""

    id: int
    start: datetime
    end: datetime
    channel: int | None
    note: str
    created_at: datetime
    edited_at: datetime | None


class WeekSummary(BaseModel):
    """A week with marks or a Reveal, as the week picker shows it."""

    week_start: date
    marks: int
    revealed_at: datetime | None
    hits: int | None
    misses: int | None
    false_marks: int | None


class ReplayWeeks:
    """The ESA weeks' marks and reveals in PostgreSQL."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def summaries(self) -> list[WeekSummary]:
        """Return every week with a record, oldest first."""
        with self._pool.connection() as connection:
            cursor = connection.cursor(row_factory=class_row(WeekSummary))
            return cursor.execute(
                "SELECT w.week_start, count(m.id)::int AS marks, w.revealed_at, w.hits, "
                "w.misses, w.false_marks FROM replay_week w "
                "LEFT JOIN replay_mark m ON m.week_start = w.week_start "
                "GROUP BY w.week_start ORDER BY w.week_start"
            ).fetchall()

    def marks(self, week: date) -> list[Mark]:
        """Return a week's marks, earliest first."""
        with self._pool.connection() as connection:
            return _marks(connection, week)

    def revealed_at(self, week: date) -> datetime | None:
        """Return when the week was revealed; None while it hasn't been."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT revealed_at FROM replay_week WHERE week_start = %s", (week,)
            ).fetchone()
        return None if row is None else row[0]

    def add(self, week: date, mark: MarkRequest, at: datetime) -> Mark:
        """Keep a new mark; raises MarkOutOfWeek or WeekRevealed."""
        _check(week, mark)
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO replay_week (week_start, opened_at) VALUES (%s, %s) "
                "ON CONFLICT (week_start) DO NOTHING",
                (week, at),
            )
            _refuse_if_revealed(connection, week)
            cursor = connection.cursor(row_factory=class_row(Mark))
            kept = cursor.execute(
                "INSERT INTO replay_mark (week_start, start_at, end_at, channel, note, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s) "
                f"RETURNING {_MARK_COLUMNS}",
                (week, mark.start, mark.end, mark.channel, mark.note, at),
            ).fetchone()
        assert kept is not None
        return kept

    def edit(self, week: date, mark_id: int, mark: MarkRequest, at: datetime) -> Mark:
        """Change a mark; raises MarkOutOfWeek, WeekRevealed or NoSuchMark."""
        _check(week, mark)
        with self._pool.connection() as connection:
            _refuse_if_revealed(connection, week)
            cursor = connection.cursor(row_factory=class_row(Mark))
            kept = cursor.execute(
                "UPDATE replay_mark SET start_at = %s, end_at = %s, channel = %s, note = %s, "
                "edited_at = %s WHERE id = %s AND week_start = %s "
                f"RETURNING {_MARK_COLUMNS}",
                (mark.start, mark.end, mark.channel, mark.note, at, mark_id, week),
            ).fetchone()
        if kept is None:
            raise NoSuchMark(f"No mark {mark_id} in the week of {week}")
        return kept

    def remove(self, week: date, mark_id: int) -> None:
        """Remove a mark; raises WeekRevealed or NoSuchMark."""
        with self._pool.connection() as connection:
            _refuse_if_revealed(connection, week)
            removed = connection.execute(
                "DELETE FROM replay_mark WHERE id = %s AND week_start = %s", (mark_id, week)
            ).rowcount
        if removed == 0:
            raise NoSuchMark(f"No mark {mark_id} in the week of {week}")


_MARK_COLUMNS = "id, start_at AS start, end_at AS end, channel, note, created_at, edited_at"


def week_span(week: date) -> tuple[datetime, datetime]:
    """A week's Monday 00:00 UTC and the next Monday's."""
    start = datetime.combine(week, time(), tzinfo=UTC)
    return start, start + WEEK


def _check(week: date, mark: MarkRequest) -> None:
    if week.weekday() != 0:
        raise MarkOutOfWeek(f"{week} isn't a Monday: a week starts on one")
    start, end = week_span(week)
    if not start <= mark.start < mark.end <= end:
        raise MarkOutOfWeek("A mark must start before it ends, inside its week")


def _marks(connection: Connection, week: date) -> list[Mark]:
    cursor = connection.cursor(row_factory=class_row(Mark))
    return cursor.execute(
        f"SELECT {_MARK_COLUMNS} FROM replay_mark WHERE week_start = %s ORDER BY start_at, id",
        (week,),
    ).fetchall()


def _refuse_if_revealed(connection: Connection, week: date) -> None:
    # The row lock keeps a Reveal from slipping in between this check and the change.
    row = connection.execute(
        "SELECT revealed_at FROM replay_week WHERE week_start = %s FOR UPDATE", (week,)
    ).fetchone()
    if row is not None and row[0] is not None:
        raise WeekRevealed(f"The week of {week} has been revealed: its marks can't change")
