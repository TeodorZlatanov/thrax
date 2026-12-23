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

from thrax.made_by import MadeBy
from thrax.ops.made_by_columns import kept, made_by

type StartedFrom = Literal["file", "live"]
type EndedBy = Literal["plan", "instructor", "restart"]
type ActionKind = Literal["clock", "inject", "clear", "reveal", "end"]
type FaultSource = Literal["drawn", "injected"]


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
    by: MadeBy | None = None
    """Who started it."""


class RunAction(BaseModel):
    """An Instructor action on a run, or its end."""

    action: ActionKind
    scenario_at: datetime
    detail: dict
    by: MadeBy | None
    """None for a run that ended by itself."""


class RunFault(BaseModel):
    """One Fault of a run: its kind and settings, its onset on the Scenario clock, and its fate."""

    id: int
    fault: dict
    """The kind and settings, as the Simulator takes them."""
    recovered_when: dict | None
    onset_at: datetime
    source: FaultSource
    cleared_at: datetime | None
    known_in_advance: bool
    detect_after_s: float | None = None
    """The debrief's measured times, in Scenario seconds from the onset; None until measured, or
    never reached."""
    diagnose_after_s: float | None = None
    recover_after_s: float | None = None
    measured_at: datetime | None = None
    """When the times were measured, in real UTC; None until then."""


_FAULT_COLUMNS = (
    "id, fault, recovered_when, onset_at, source, cleared_at, known_in_advance, "
    "detect_after_s, diagnose_after_s, recover_after_s, measured_at"
)


class RunInProgress(Exception):
    """Another run is active; it must end before the next starts."""

    def __init__(self, run: ScenarioRun) -> None:
        """Name the run in progress."""
        super().__init__(f"{run.scenario.title} is running. End the run in progress first.")
        self.run = run


_COLUMNS = (
    "id, scenario_id, scenario_version, scenario, started_from, started_at, ended_at, "
    f"clock_start, clock_end, ended_by, {made_by()}"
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

    def every(self, scenario_id: str | None = None) -> list[ScenarioRun]:
        """Return every run, newest first; only `scenario_id`'s when given."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(ScenarioRun)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM scenario_run "
                "WHERE %s::text IS NULL OR scenario_id = %s ORDER BY id DESC",
                (scenario_id, scenario_id),
            )
            return cursor.fetchall()

    def get(self, run_id: int) -> ScenarioRun | None:
        """Return run `run_id`, if there is one."""
        return self._one(f"SELECT {_COLUMNS} FROM scenario_run WHERE id = %s", (run_id,))

    def newest(self) -> ScenarioRun | None:
        """Return the run that started last, ended or not."""
        return self._one(f"SELECT {_COLUMNS} FROM scenario_run ORDER BY id DESC LIMIT 1", ())

    def reserve_id(self) -> int:
        """Reserve the next run's id, so a run's services can be told it before it is recorded."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT nextval(pg_get_serial_sequence('scenario_run', 'id'))"
            ).fetchone()
        assert row is not None
        return int(row[0])

    def start(
        self,
        *,
        run_id: int,
        scenario_id: str,
        scenario_version: int,
        scenario: RunScenario,
        started_from: StartedFrom,
        started_at: datetime,
        clock_start: datetime,
        by: MadeBy | None,
    ) -> ScenarioRun:
        """Record a run as started; raises RunInProgress if one already is."""
        try:
            run = self._one(
                f"""
                INSERT INTO scenario_run
                  (id, scenario_id, scenario_version, scenario, started_from, started_at,
                   clock_start, by_account, by_role)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING {_COLUMNS}
                """,
                (
                    run_id,
                    scenario_id,
                    scenario_version,
                    Json(scenario.model_dump(mode="json")),
                    started_from,
                    started_at,
                    clock_start,
                    *kept(by),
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
        self,
        run_id: int,
        kind: ActionKind,
        *,
        at: datetime,
        scenario_at: datetime,
        detail: dict,
        by: MadeBy | None,
    ) -> None:
        """Record an Instructor action on run `run_id`, at real and Scenario time."""
        with self._pool.connection() as connection:
            connection.execute(
                """
                INSERT INTO scenario_action
                  (run_id, at, scenario_at, action, detail, by_account, by_role)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (run_id, at, scenario_at, kind, Json(detail), *kept(by)),
            )

    def actions(self, run_id: int) -> list[RunAction]:
        """Return run `run_id`'s actions, oldest first."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(RunAction)) as cursor,
        ):
            cursor.execute(
                f"SELECT action, scenario_at, detail, {made_by()} FROM scenario_action "
                "WHERE run_id = %s ORDER BY at, id",
                (run_id,),
            )
            return cursor.fetchall()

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

    def next_fault_id(self) -> int:
        """Reserve a Fault's id, so the Simulator can take the Fault before it is recorded."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT nextval(pg_get_serial_sequence('scenario_fault', 'id'))"
            ).fetchone()
        assert row is not None
        return row[0]

    def add_fault(
        self,
        run_id: int,
        *,
        fault_id: int,
        fault: dict,
        recovered_when: dict | None,
        onset_at: datetime,
        source: FaultSource,
        known_in_advance: bool,
    ) -> RunFault:
        """Record a Fault of run `run_id` under its reserved id."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(RunFault)) as cursor,
        ):
            cursor.execute(
                f"""
                INSERT INTO scenario_fault
                  (id, run_id, fault, recovered_when, onset_at, source, known_in_advance)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING {_FAULT_COLUMNS}
                """,
                (
                    fault_id,
                    run_id,
                    Json(fault),
                    None if recovered_when is None else Json(recovered_when),
                    onset_at,
                    source,
                    known_in_advance,
                ),
            )
            added = cursor.fetchone()
        assert added is not None
        return added

    def faults(self, run_id: int) -> list[RunFault]:
        """Return run `run_id`'s Faults, by onset."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(RunFault)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_FAULT_COLUMNS} FROM scenario_fault WHERE run_id = %s "
                "ORDER BY onset_at, id",
                (run_id,),
            )
            return cursor.fetchall()

    def clear_fault(self, run_id: int, fault_id: int, at: datetime) -> RunFault | None:
        """Record run `run_id`'s Fault `fault_id` cleared at `at`; None if it has no such Fault."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(RunFault)) as cursor,
        ):
            cursor.execute(
                f"UPDATE scenario_fault SET cleared_at = %s "
                f"WHERE id = %s AND run_id = %s AND cleared_at IS NULL "
                f"RETURNING {_FAULT_COLUMNS}",
                (at, fault_id, run_id),
            )
            return cursor.fetchone()

    def revealed(self, run_id: int) -> bool:
        """Return whether the Instructor has revealed run `run_id`'s truth."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM scenario_action WHERE run_id = %s AND action = 'reveal'", (run_id,)
            ).fetchone()
        return row is not None

    def mark_drawn_known(self, run_id: int) -> None:
        """Mark run `run_id`'s drawn Faults known in advance: they were revealed before its end."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE scenario_fault SET known_in_advance = true "
                "WHERE run_id = %s AND source = 'drawn'",
                (run_id,),
            )

    def record_times(
        self,
        fault_id: int,
        *,
        detect_s: float | None,
        diagnose_s: float | None,
        recover_s: float | None,
        at: datetime,
    ) -> None:
        """Keep Fault `fault_id`'s measured times, measured at real UTC `at`."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE scenario_fault SET detect_after_s = %s, diagnose_after_s = %s, "
                "recover_after_s = %s, measured_at = %s WHERE id = %s",
                (detect_s, diagnose_s, recover_s, at, fault_id),
            )
