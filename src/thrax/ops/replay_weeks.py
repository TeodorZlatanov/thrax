"""Replay marks and reveals (D36): what the Operator marked in each ESA week, until its Reveal.

A week's record starts with its first mark. Marks change freely until the week is revealed; after
that nothing changes them. The records belong to no mission: a Replay is practice, not flying.
"""

from datetime import UTC, date, datetime, time, timedelta

from psycopg import Connection
from psycopg.rows import class_row
from psycopg.types.json import Json
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from thrax.made_by import MadeBy
from thrax.ops.made_by_columns import kept as who_kept
from thrax.ops.replay_truth import Label

WEEK = timedelta(days=7)


COUNTED = ("Anomaly", "Rare Event")
"""The categories a mark is scored against; Communication Gaps are drawn but never counted."""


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
    """A kept mark; once the week is revealed, whether it hit an Anomaly or a Rare Event."""

    id: int
    start: datetime
    end: datetime
    channel: int | None
    note: str
    created_at: datetime
    edited_at: datetime | None
    hit: bool | None = None


class RevealedLabel(Label):
    """One of ESA's labels as revealed: found when a mark overlaps it; None for a gap."""

    found: bool | None


class Score(BaseModel):
    """A revealed week's score, counted by ESA's ID: one anomaly on several channels is one."""

    found: int
    of: int
    false_marks: int


class Revealed(BaseModel):
    """What Reveal kept: the labels as revealed, and the score."""

    revealed_at: datetime
    labels: list[RevealedLabel]
    score: Score


class WeekSummary(BaseModel):
    """A week with marks or a Reveal, as the week picker shows it; its score once revealed."""

    week_start: date
    marks: int
    revealed_at: datetime | None
    score: Score | None


def overlaps(mark: Mark, label: Label) -> bool:
    """Whether a mark and a label share any time; touching at an instant counts."""
    return mark.start <= label.end and label.start <= mark.end


def score(marks: list[Mark], labels: list[Label]) -> tuple[list[Mark], list[RevealedLabel], Score]:
    """Score marks against labels, by time alone, whatever channel a mark names.

    A hit is a mark overlapping any Anomaly or Rare Event; a found label is one of those some mark
    overlaps, counted once per ESA ID; the rest of the marks are false.
    """
    counted = [label for label in labels if label.category in COUNTED]
    scored = [
        mark.model_copy(update={"hit": any(overlaps(mark, label) for label in counted)})
        for mark in marks
    ]
    found_ids = {label.id for label in counted if any(overlaps(mark, label) for mark in marks)}
    revealed = [
        RevealedLabel(
            **label.model_dump(include=set(Label.model_fields)),
            found=(label.id in found_ids) if label.category in COUNTED else None,
        )
        for label in labels
    ]
    return (
        scored,
        revealed,
        Score(
            found=len(found_ids),
            of=len({label.id for label in counted}),
            false_marks=sum(1 for mark in scored if not mark.hit),
        ),
    )


_REVEALED_LABELS = TypeAdapter(list[RevealedLabel])


class ReplayWeeks:
    """The ESA weeks' marks and reveals in PostgreSQL."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def summaries(self) -> list[WeekSummary]:
        """Return every week with a record, oldest first."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT w.week_start, count(m.id)::int, w.revealed_at, w.labels, w.misses, "
                "w.false_marks FROM replay_week w "
                "LEFT JOIN replay_mark m ON m.week_start = w.week_start "
                "GROUP BY w.week_start ORDER BY w.week_start"
            ).fetchall()
        return [
            WeekSummary(
                week_start=week_start,
                marks=marks,
                revealed_at=revealed_at,
                score=None
                if labels is None
                else _kept_score(_REVEALED_LABELS.validate_python(labels), misses, false_marks),
            )
            for week_start, marks, revealed_at, labels, misses, false_marks in rows
        ]

    def marks(self, week: date) -> list[Mark]:
        """Return a week's marks, earliest first."""
        with self._pool.connection() as connection:
            return _marks(connection, week)

    def revealed(self, week: date) -> Revealed | None:
        """Return what the week's Reveal kept; None while it hasn't been revealed."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT revealed_at, labels, misses, false_marks FROM replay_week "
                "WHERE week_start = %s AND revealed_at IS NOT NULL",
                (week,),
            ).fetchone()
        if row is None:
            return None
        revealed_at, kept, misses, false_marks = row
        labels = _REVEALED_LABELS.validate_python(kept)
        return Revealed(
            revealed_at=revealed_at,
            labels=labels,
            score=_kept_score(labels, misses, false_marks),
        )

    def scored_marks(self, week: date) -> list[Mark]:
        """Return a week's marks, each marked hit or not once the week is revealed."""
        marks = self.marks(week)
        revealed = self.revealed(week)
        if revealed is None:
            return marks
        scored, _, _ = score(marks, list(revealed.labels))
        return scored

    def reveal(
        self, week: date, labels: list[Label], at: datetime, *, by: MadeBy | None
    ) -> Revealed:
        """Keep the week's labels, freeze its marks and score them; raises WeekRevealed."""
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO replay_week (week_start, opened_at) VALUES (%s, %s) "
                "ON CONFLICT (week_start) DO NOTHING",
                (week, at),
            )
            _refuse_if_revealed(connection, week)
            marks = _marks(connection, week)
            _, revealed, counted = score(marks, labels)
            connection.execute(
                "UPDATE replay_week SET revealed_at = %s, labels = %s, hits = %s, misses = %s, "
                "false_marks = %s, by_account = %s, by_role = %s WHERE week_start = %s",
                (
                    at,
                    Json([each.model_dump(mode="json") for each in revealed]),
                    len(marks) - counted.false_marks,
                    counted.of - counted.found,
                    counted.false_marks,
                    *who_kept(by),
                    week,
                ),
            )
        return Revealed(revealed_at=at, labels=revealed, score=counted)

    def add(self, week: date, mark: MarkRequest, at: datetime, *, by: MadeBy | None) -> Mark:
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
                "INSERT INTO replay_mark (week_start, start_at, end_at, channel, note, created_at, "
                "by_account, by_role) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                f"RETURNING {_MARK_COLUMNS}",
                (week, mark.start, mark.end, mark.channel, mark.note, at, *who_kept(by)),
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


def _kept_score(labels: list[RevealedLabel], misses: int, false_marks: int) -> Score:
    """A revealed week's score from what Reveal kept: its counted labels, misses and false marks."""
    counted = len({label.id for label in labels if label.found is not None})
    return Score(found=counted - misses, of=counted, false_marks=false_marks)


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
