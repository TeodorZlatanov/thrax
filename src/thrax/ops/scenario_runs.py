"""Scenario runs (D22): each run as it went, and every Instructor action in it.

One run at a time: the database refuses a second active run, and a finished run never changes.
"""

from datetime import datetime
from typing import Literal, LiteralString

import psycopg
from psycopg.rows import class_row
from psycopg.types.json import Json
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

type StartedFrom = Literal["file", "live"]
type EndedBy = Literal["plan", "instructor", "restart"]
type ActionKind = Literal["clock", "end"]


class RunScenario(BaseModel):
    """The Scenario as the run took it, kept with the run whatever its file says later."""

    title: str
    length_hours: float
    start: dict
    """The start state loaded into the run's Simulator."""


class ScenarioRun(BaseModel):
    """One run: what it ran, from where, and how it ended; times are real UTC unless `clock_`."""

    id: int
    scenario_id: str
    scenario_version: int
    scenario: RunScenario
    started_from: StartedFrom
    started_at: datetime
    ended_at: datetime | None
    clock_start: datetime
    """The Scenario clock's time when the run began."""
    clock_end: datetime | None
    ended_by: EndedBy | None


class RunInProgress(Exception):
    """Another run is active; it must end before the next starts."""

    def __init__(self, run: ScenarioRun) -> None:
        """Name the run in progress."""
        super().__init__(f"{run.scenario.title} is running. End the run in progress first.")
        self.run = run


_COLUMNS = (
    "id, scenario_id, scenario_version, scenario, started_from, started_at, ended_at, "
    "clock_start, clock_end, ended_by"
)


class ScenarioRuns:
    """The runs in PostgreSQL; only `ops` writes them."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Keep runs in the database behind `pool`."""
        self._pool = pool

    def _one(self, query: LiteralString, params: tuple) -> ScenarioRun | None:
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(ScenarioRun)) as cursor,
        ):
            cursor.execute(query, params)
            return cursor.fetchone()

    def active(self) -> ScenarioRun | None:
        """Return the run in progress, if there is one."""
        return self._one(f"SELECT {_COLUMNS} FROM scenario_run WHERE ended_at IS NULL", ())

    def newest(self) -> ScenarioRun | None:
        """Return the run that started last, ended or not."""
        return self._one(f"SELECT {_COLUMNS} FROM scenario_run ORDER BY id DESC LIMIT 1", ())

    def start(
        self,
        *,
        scenario_id: str,
        scenario_version: int,
        scenario: RunScenario,
        started_from: StartedFrom,
        started_at: datetime,
        clock_start: datetime,
    ) -> ScenarioRun:
        """Record a run as started; raises RunInProgress if one already is."""
        try:
            run = self._one(
                f"""
                INSERT INTO scenario_run
                  (scenario_id, scenario_version, scenario, started_from, started_at, clock_start)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING {_COLUMNS}
                """,
                (
                    scenario_id,
                    scenario_version,
                    Json(scenario.model_dump(mode="json")),
                    started_from,
                    started_at,
                    clock_start,
                ),
            )
        except psycopg.errors.UniqueViolation:
            active = self.active()
            if active is None:
                raise
            raise RunInProgress(active) from None
        assert run is not None
        return run

    def record_action(
        self, run_id: int, kind: ActionKind, *, at: datetime, scenario_at: datetime, detail: dict
    ) -> None:
        """Record an Instructor action on run `run_id`, at real and Scenario time."""
        with self._pool.connection() as connection:
            connection.execute(
                """
                INSERT INTO scenario_action (run_id, at, scenario_at, action, detail)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (run_id, at, scenario_at, kind, Json(detail)),
            )

    def actions(self, run_id: int) -> list[tuple[str, datetime, dict]]:
        """Return run `run_id`'s actions, oldest first: each kind, Scenario time and detail."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT action, scenario_at, detail FROM scenario_action "
                "WHERE run_id = %s ORDER BY at, id",
                (run_id,),
            ).fetchall()
        return [(kind, scenario_at, detail) for kind, scenario_at, detail in rows]

    def end(
        self, run_id: int, *, at: datetime, clock_end: datetime, ended_by: EndedBy
    ) -> ScenarioRun | None:
        """End run `run_id`; None if it had already ended."""
        return self._one(
            f"""
            UPDATE scenario_run SET ended_at = %s, clock_end = %s, ended_by = %s
            WHERE id = %s AND ended_at IS NULL
            RETURNING {_COLUMNS}
            """,
            (at, clock_end, ended_by, run_id),
        )

    def last_ends(self) -> dict[str, datetime]:
        """Return each Scenario's last run's end, by Scenario id."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT scenario_id, max(ended_at) FROM scenario_run "
                "WHERE ended_at IS NOT NULL GROUP BY scenario_id"
            ).fetchall()
        return dict(rows)
