"""Procedure runs (D18): each run and each step's outcome, stored the moment it is made.

Every change names the step it is for and is refused unless that step is the current one, so a
second tab or a double click can't record a step twice. Each change and its Logbook entry are
written in one transaction.
"""

from datetime import datetime
from typing import Literal

from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg.rows import class_row
from psycopg.types.json import Json
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, TypeAdapter

from thrax.made_by import MadeBy
from thrax.ops.checks import CheckReading
from thrax.ops.logbook import LIVE, AutomaticEntry, write_automatic
from thrax.ops.made_by_columns import kept, made_by
from thrax.ops.procedures import Procedure, Step

type RunOutcome = Literal["ACTIVE", "COMPLETED", "ABORTED"]
type StepOutcome = Literal["SIGNED OFF", "SKIPPED", "PASS", "FAIL", "FAILED"]

_STEPS = TypeAdapter(list[Step])


class StepRecord(BaseModel):
    """A step that has opened: when, and once done, its outcome and what was seen."""

    index: int
    """The step's place in the run, from 0."""
    opened_at: datetime
    done_at: datetime | None
    outcome: StepOutcome | None
    reason: str | None
    """Why it was skipped."""
    value: str | None
    """A Telemetry check's value when it was signed off."""
    command_id: str | None
    """The Command a Command step sent, as Yamcs names it."""
    command_outcome: str | None
    """How that Command's verification ended."""
    by: MadeBy | None
    """Who signed it off or skipped it."""


class Run(BaseModel):
    """One run of a Procedure, with a copy of its steps as they were when it started."""

    id: int
    procedure_id: str
    version: int
    title: str
    steps: list[Step]
    started_at: datetime
    ended_at: datetime | None
    outcome: RunOutcome
    reason: str | None
    """Why it was aborted."""
    step_records: list[StepRecord]
    """The steps opened so far, in order; while ACTIVE, the last is the current one."""
    by: MadeBy | None
    """Who started it."""
    ended_by: MadeBy | None
    """Who signed off its last step, or aborted it."""
    reading: CheckReading | None = None
    """While the current step is a Telemetry check, what it sees now; read on each answer."""

    @property
    def current(self) -> StepRecord | None:
        """The step waiting for the Operator, or None once the run has ended."""
        return self.step_records[-1] if self.outcome == "ACTIVE" else None


class RunSummary(BaseModel):
    """A run as the past runs card and the Procedure list show it."""

    id: int
    procedure_id: str
    version: int
    title: str
    started_at: datetime
    ended_at: datetime | None
    outcome: RunOutcome
    reason: str | None


class RunActive(Exception):
    """Another run is active; only one may be."""

    def __init__(self, title: str) -> None:
        """Name the active run's Procedure."""
        super().__init__(f"Finish or abort {title} first.")


class RunNotFound(Exception):
    """No run has that id."""


class NotTheCurrentStep(Exception):
    """A change named a step that isn't the current one, or a run that has ended."""


class CantBeRun(Exception):
    """The Procedure's file has a problem."""


class CommandAlreadySent(Exception):
    """The Command step already sent a different Command; sending another would repeat it."""


class NotReady(Exception):
    """The current step can't be signed off yet, such as a check with no fresh value."""


class _RunRow(BaseModel):
    id: int
    procedure_id: str
    version: int
    title: str
    steps: list[dict]
    started_at: datetime
    ended_at: datetime | None
    outcome: RunOutcome
    reason: str | None
    by: MadeBy | None
    ended_by: MadeBy | None


_SUMMARY_COLUMNS = "id, procedure_id, version, title, started_at, ended_at, outcome, reason"
_RUN_COLUMNS = (
    "id, procedure_id, version, title, steps, started_at, ended_at, outcome, reason, "
    f"{made_by()}, {made_by('ended_by')}"
)
_STEP_COLUMNS = (
    f"index, opened_at, done_at, outcome, reason, value, command_id, command_outcome, {made_by()}"
)


def _versioned(title: str, version: int) -> str:
    return f"{title} v{version}"


class Runs:
    """The runs in PostgreSQL; a finished run and a done step are never changed."""

    def __init__(self, pool: ConnectionPool, mission: str = LIVE) -> None:
        """Read and write `mission`'s runs through `pool`, whose database is at head."""
        self._pool = pool
        self._mission = mission

    def start(self, procedure: Procedure, at: datetime, *, by: MadeBy | None) -> Run:
        """Start a run of `procedure` at `at`, on its first step; raises RunActive or CantBeRun."""
        if procedure.problem is not None or procedure.version is None:
            raise CantBeRun(f"Can't be run: {procedure.problem}")
        with self._pool.connection() as connection:
            active = connection.execute(
                "SELECT title FROM procedure_run WHERE outcome = 'ACTIVE' AND mission = %s",
                (self._mission,),
            ).fetchone()
            if active is not None:
                raise RunActive(active[0])
            # A start racing another past the check above still meets the one-active index.
            try:
                row = connection.execute(
                    "INSERT INTO procedure_run (procedure_id, version, title, steps, started_at, "
                    "outcome, mission, by_account, by_role) "
                    "VALUES (%s, %s, %s, %s, %s, 'ACTIVE', %s, %s, %s) RETURNING id",
                    (
                        procedure.id,
                        procedure.version,
                        procedure.title,
                        Json(_STEPS.dump_python(procedure.steps, mode="json")),
                        at,
                        self._mission,
                        *kept(by),
                    ),
                ).fetchone()
            except UniqueViolation as error:
                raise RunActive(procedure.title) from error
            assert row is not None
            run_id = row[0]
            connection.execute(
                "INSERT INTO procedure_step (run_id, index, opened_at) VALUES (%s, 0, %s)",
                (run_id, at),
            )
            write_automatic(
                connection,
                AutomaticEntry(
                    mission=self._mission,
                    at=at,
                    kind="procedure",
                    text=f"Procedure started · {_versioned(procedure.title, procedure.version)}",
                    subject_kind="run",
                    subject_id=str(run_id),
                    source_key=f"procedure-started:{run_id}",
                    by=by,
                ),
            )
            return self._read(connection, run_id)

    def active(self) -> Run | None:
        """Return the active run, if there is one."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT id FROM procedure_run WHERE outcome = 'ACTIVE' AND mission = %s",
                (self._mission,),
            ).fetchone()
            return None if row is None else self._read(connection, row[0])

    def get(self, run_id: int) -> Run:
        """Return one run; raises RunNotFound."""
        with self._pool.connection() as connection:
            return self._read(connection, run_id)

    def newest(self, limit: int) -> list[RunSummary]:
        """Return the newest `limit` runs, newest first, the active one among them."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(RunSummary)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM procedure_run WHERE mission = %s "
                "ORDER BY started_at DESC, id DESC LIMIT %s",
                (self._mission, limit),
            )
            return cursor.fetchall()

    def last_runs(self) -> dict[str, RunSummary]:
        """Return each Procedure's newest run, by the Procedure's id."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(RunSummary)) as cursor,
        ):
            cursor.execute(
                f"SELECT DISTINCT ON (procedure_id) {_SUMMARY_COLUMNS} FROM procedure_run "
                "WHERE mission = %s ORDER BY procedure_id, started_at DESC, id DESC",
                (self._mission,),
            )
            return {run.procedure_id: run for run in cursor.fetchall()}

    def finish_step(
        self,
        run_id: int,
        index: int,
        at: datetime,
        outcome: StepOutcome,
        *,
        by: MadeBy | None,
        reason: str | None = None,
        value: str | None = None,
        command_outcome: str | None = None,
    ) -> Run:
        """Record the current step's outcome and open the next, or complete the run after the last.

        Raises RunNotFound, or NotTheCurrentStep when `index` isn't the run's current step.
        """
        with self._pool.connection() as connection:
            run = self._lock_current(connection, run_id, index)
            connection.execute(
                "UPDATE procedure_step SET done_at = %s, outcome = %s, reason = %s, value = %s, "
                "command_outcome = %s, by_account = %s, by_role = %s "
                "WHERE run_id = %s AND index = %s",
                (at, outcome, reason, value, command_outcome, *kept(by), run_id, index),
            )
            if index + 1 < len(run.steps):
                connection.execute(
                    "INSERT INTO procedure_step (run_id, index, opened_at) VALUES (%s, %s, %s)",
                    (run_id, index + 1, at),
                )
            else:
                connection.execute(
                    "UPDATE procedure_run SET outcome = 'COMPLETED', ended_at = %s, "
                    "ended_by_account = %s, ended_by_role = %s WHERE id = %s",
                    (at, *kept(by), run_id),
                )
                finished = self._read(connection, run_id)
                write_automatic(
                    connection,
                    AutomaticEntry(
                        mission=self._mission,
                        at=at,
                        kind="procedure",
                        text=f"Procedure COMPLETED · {_versioned(run.title, run.version)}"
                        f" · {_tally(finished)}",
                        subject_kind="run",
                        subject_id=str(run_id),
                        source_key=f"procedure-completed:{run_id}",
                        by=by,
                    ),
                )
            return self._read(connection, run_id)

    def record_command(self, run_id: int, index: int, command_id: str) -> Run:
        """Record the Command the current step sent, as soon as it is sent.

        Recording the same id again changes nothing; another id raises CommandAlreadySent, so a
        second tab can't send the step's Command twice. Also raises RunNotFound and
        NotTheCurrentStep.
        """
        with self._pool.connection() as connection:
            run = self._lock_current(connection, run_id, index)
            if run.steps[index].kind != "command":
                raise NotTheCurrentStep(f"Step {index + 1} isn't a Command step")
            sent = run.step_records[-1].command_id
            if sent is not None and sent != command_id:
                raise CommandAlreadySent(f"Step {index + 1} already sent {sent}")
            connection.execute(
                "UPDATE procedure_step SET command_id = %s WHERE run_id = %s AND index = %s",
                (command_id, run_id, index),
            )
            return self._read(connection, run_id)

    def abort(self, run_id: int, at: datetime, reason: str, *, by: MadeBy | None) -> Run:
        """End the run ABORTED at its current step; raises RunNotFound or NotTheCurrentStep.

        It names no step: the Operator aborts the run, wherever another tab has taken it.
        """
        with self._pool.connection() as connection:
            run = self._lock_current(connection, run_id, None)
            index = run.step_records[-1].index
            connection.execute(
                "UPDATE procedure_run SET outcome = 'ABORTED', ended_at = %s, reason = %s, "
                "ended_by_account = %s, ended_by_role = %s WHERE id = %s",
                (at, reason, *kept(by), run_id),
            )
            write_automatic(
                connection,
                AutomaticEntry(
                    mission=self._mission,
                    at=at,
                    kind="procedure",
                    text=f"Procedure ABORTED · {_versioned(run.title, run.version)}"
                    f" · at step {index + 1}: {reason}",
                    subject_kind="run",
                    subject_id=str(run_id),
                    source_key=f"procedure-aborted:{run_id}",
                    by=by,
                ),
            )
            return self._read(connection, run_id)

    def _lock_current(self, connection: Connection, run_id: int, index: int | None) -> Run:
        """Lock the run against a racing change and return it, if `index` is its current step.

        An `index` of None takes whichever step is current.
        """
        locked = connection.execute(
            "SELECT id FROM procedure_run WHERE id = %s AND mission = %s FOR UPDATE",
            (run_id, self._mission),
        ).fetchone()
        if locked is None:
            raise RunNotFound(f"There is no run {run_id}")
        run = self._read(connection, run_id)
        current_step(run, index)
        return run

    def _read(self, connection: Connection, run_id: int) -> Run:
        with connection.cursor(row_factory=class_row(_RunRow)) as cursor:
            cursor.execute(
                f"SELECT {_RUN_COLUMNS} FROM procedure_run WHERE id = %s AND mission = %s",
                (run_id, self._mission),
            )
            row = cursor.fetchone()
        if row is None:
            raise RunNotFound(f"There is no run {run_id}")
        with connection.cursor(row_factory=class_row(StepRecord)) as cursor:
            cursor.execute(
                f"SELECT {_STEP_COLUMNS} FROM procedure_step WHERE run_id = %s ORDER BY index",
                (run_id,),
            )
            records = cursor.fetchall()
        return Run(
            **row.model_dump(exclude={"steps"}),
            steps=_STEPS.validate_python(row.steps),
            step_records=records,
        )


def current_step(run: Run, index: int | None) -> StepRecord:
    """Return the run's current step, if it is step `index`; None takes whichever is current.

    Raises NotTheCurrentStep when the run has ended or another step is current.
    """
    current = run.current
    if current is None:
        raise NotTheCurrentStep(f"The run has ended {run.outcome}")
    if index is not None and current.index != index:
        raise NotTheCurrentStep(
            f"Step {index + 1} isn't the current step; step {current.index + 1} is"
        )
    return current


def _tally(run: Run) -> str:
    """Say how many steps the run had, and how many were skipped or failed: "7 steps, 1 skipped"."""
    outcomes = [record.outcome for record in run.step_records]
    parts = [f"{len(run.steps)} steps"]
    skipped = outcomes.count("SKIPPED")
    failed = outcomes.count("FAIL") + outcomes.count("FAILED")
    if skipped:
        parts.append(f"{skipped} skipped")
    if failed:
        parts.append(f"{failed} failed")
    return ", ".join(parts)
