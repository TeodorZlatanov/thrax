"""Pass plans (D41): the approved ones, and the changes by hand to the proposal."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from psycopg.rows import class_row
from psycopg.types.json import Json
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.made_by import MadeBy
from thrax.ops.logbook import AutomaticEntry, write_automatic
from thrax.ops.made_by_columns import kept, made_by
from thrax.ops.pass_plan import PassPlan, PlannedConflict

SAME_OVERLAP_WITHIN = timedelta(minutes=5)
"""How far a newer element set may move an overlap: seconds, so this is generous. A conflict's id
moves with it, so a change is matched by the overlap, not by the id."""


class PlanChange(BaseModel):
    """The Operator's change to one conflict of the proposal."""

    station_id: str
    first_spacecraft: int
    second_spacecraft: int
    overlap_start: datetime
    overlap_end: datetime
    chosen: int | None
    """None gives the conflict back to its points."""
    made_at: datetime

    def is_about(self, station_id: str, one: int, other: int, overlap_start: datetime) -> bool:
        """Whether it is about the overlap of `one` and `other` that starts at `overlap_start`."""
        return (
            self.station_id == station_id
            and {self.first_spacecraft, self.second_spacecraft} == {one, other}
            and abs(self.overlap_start - overlap_start) <= SAME_OVERLAP_WITHIN
        )


class ApprovedSpan(BaseModel):
    """When the newest plan was approved, and until when it reaches."""

    approved_at: datetime
    until: datetime
    by: MadeBy | None
    """Who approved it."""


class PassPlans:
    """The approved plans and the changes in PostgreSQL; both are only added to."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def change(self, change: PlanChange, *, by: MadeBy | None) -> None:
        """Keep a change; a later one about the same overlap takes its place."""
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO pass_plan_change (station_id, first_spacecraft, second_spacecraft, "
                "overlap_start, overlap_end, chosen, made_at, by_account, by_role) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    change.station_id,
                    change.first_spacecraft,
                    change.second_spacecraft,
                    change.overlap_start,
                    change.overlap_end,
                    change.chosen,
                    change.made_at,
                    *kept(by),
                ),
            )

    def changes(self, now: datetime) -> list[PlanChange]:
        """Return the changes about overlaps still to end, newest first."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(PlanChange)) as cursor,
        ):
            cursor.execute(
                "SELECT station_id, first_spacecraft, second_spacecraft, overlap_start, "
                "overlap_end, chosen, made_at FROM pass_plan_change WHERE overlap_end > %s "
                "ORDER BY id DESC",
                (now,),
            )
            return cursor.fetchall()

    def approve(
        self,
        plan: PassPlan,
        decided: Sequence[PlannedConflict],
        at: datetime,
        *,
        by: MadeBy | None,
    ) -> None:
        """Keep `plan` as approved at `at` for the conflicts `decided`, with its Logbook entry."""
        approved = plan.model_copy(update={"conflicts": list(decided)})
        by_hand = sum(conflict.decided_by == "hand" for conflict in decided)
        conflicts = "1 conflict" if len(decided) == 1 else f"{len(decided)} conflicts"
        with self._pool.connection() as connection:
            row = connection.execute(
                "INSERT INTO pass_plan (approved_at, until, plan, by_account, by_role) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (at, plan.until, Json(approved.model_dump(mode="json")), *kept(by)),
            ).fetchone()
            assert row is not None
            write_automatic(
                connection,
                AutomaticEntry(
                    at=at,
                    kind="pass",
                    text=f"Pass plan approved · {conflicts}, {by_hand} by hand",
                    subject_kind="pass-plan",
                    subject_id=str(row[0]),
                    source_key=f"pass-plan:{row[0]}",
                    by=by,
                ),
            )

    def newest(self, now: datetime) -> ApprovedSpan | None:
        """Return the newest approved plan's times, or None when none reaches past `now`."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(ApprovedSpan)) as cursor,
        ):
            cursor.execute(
                f"SELECT approved_at, until, {made_by()} FROM pass_plan WHERE until > %s "
                "ORDER BY id DESC LIMIT 1",
                (now,),
            )
            return cursor.fetchone()
