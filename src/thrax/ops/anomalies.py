"""Anomalies (D19): investigations into off-nominal behaviour, with their evidence.

An Anomaly moves OPEN → INVESTIGATING → CLOSED, closes only with a resolution, and can be
reopened. Each state change is written with its Logbook entry in one transaction. Nothing about
an Anomaly is ever deleted: views and links are only added.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Literal

from psycopg import Connection
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.made_by import MadeBy
from thrax.ops.logbook import LIVE, AutomaticEntry, write_automatic
from thrax.ops.made_by_columns import kept, made_by

type AnomalyState = Literal["OPEN", "INVESTIGATING", "CLOSED"]
type LinkKind = Literal["alarm", "entry", "run"]

_ALLOWED: dict[AnomalyState, frozenset[AnomalyState]] = {
    "OPEN": frozenset({"INVESTIGATING", "CLOSED"}),
    "INVESTIGATING": frozenset({"CLOSED"}),
    "CLOSED": frozenset({"OPEN"}),
}


class NewView(BaseModel):
    """A Telemetry view to save: a parameter over a time range."""

    parameter: str
    start: datetime
    end: datetime


class TelemetryView(NewView):
    """A saved Telemetry view."""

    id: int
    added_at: datetime


class NewLink(BaseModel):
    """A link to add: an alarm, a Logbook entry or a run, with the label it reads as now."""

    kind: LinkKind
    target: str
    """The alarm's identity, the entry's id or the run's id, as the web names it."""
    label: str


class AnomalyLink(NewLink):
    """A linked alarm, entry or run."""

    id: int
    added_at: datetime


class StateChange(BaseModel):
    """One step in an Anomaly's history: when, the state it took, and its resolution if closed."""

    at: datetime
    state: AnomalyState
    resolution: str | None
    by: MadeBy | None


class AnomalySummary(BaseModel):
    """An Anomaly as S12's list shows it."""

    number: int
    """Shown as AN-0007."""
    title: str
    state: AnomalyState
    opened_at: datetime
    changed_at: datetime
    mission: str
    """Whose it is: a spacecraft's Live Mission, or a Scenario run."""


class Anomaly(AnomalySummary):
    """One Anomaly with its evidence and history."""

    description: str
    resolution: str | None
    views: list[TelemetryView]
    links: list[AnomalyLink]
    changes: list[StateChange]


class AnomalyNotFound(Exception):
    """No Anomaly has that number."""


class ChangeRefused(Exception):
    """The rules refuse the change, such as reopening an open Anomaly or editing a closed one."""


class NeedsResolution(Exception):
    """Closing needs a resolution."""


def anomaly_name(number: int) -> str:
    """An Anomaly's name as the Operator reads it: AN-0007."""
    return f"AN-{number:04d}"


_SUMMARY_COLUMNS = "number, title, state, opened_at, changed_at, mission"


class Anomalies:
    """The Anomalies in PostgreSQL; the database refuses to delete any of them."""

    def __init__(
        self, pool: ConnectionPool, mission: str = LIVE, *, reads: Sequence[str] | None = None
    ) -> None:
        """Read and write `mission`'s Anomalies through `pool`, whose database is at head.

        The numbers run on across missions, so an AN- number names one Anomaly anywhere. With
        `reads`, the list holds those missions' together.
        """
        self._pool = pool
        self._mission = mission
        self._reads = [mission] if reads is None else list(reads)

    def open(
        self,
        title: str,
        description: str,
        at: datetime,
        links: list[NewLink] | None = None,
        views: list[NewView] | None = None,
        *,
        by: MadeBy | None,
    ) -> Anomaly:
        """Open an Anomaly, OPEN, numbered after the last, with its first links and views."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "INSERT INTO anomaly (title, description, state, opened_at, changed_at, mission) "
                "VALUES (%s, %s, 'OPEN', %s, %s, %s) RETURNING number",
                (title, description, at, at, self._mission),
            ).fetchone()
            assert row is not None
            number = row[0]
            self._record_change(connection, number, "OPEN", None, at, f"opened · {title}", by)
            for link in links or []:
                _add_link(connection, number, link, at, by)
            for view in views or []:
                _add_view(connection, number, view, at, by)
            return self._read(connection, number)

    def all(self) -> list[AnomalySummary]:
        """Return every Anomaly: OPEN and INVESTIGATING first, then CLOSED, newest change first."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(AnomalySummary)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM anomaly WHERE mission = ANY(%s) "
                "ORDER BY state = 'CLOSED', changed_at DESC, number DESC",
                (self._reads,),
            )
            return cursor.fetchall()

    def get(self, number: int) -> Anomaly:
        """Return one Anomaly; raises AnomalyNotFound."""
        with self._pool.connection() as connection:
            return self._read(connection, number)

    def edit(
        self, number: int, title: str | None, description: str | None, at: datetime
    ) -> Anomaly:
        """Change the title or description; raises ChangeRefused once the Anomaly is CLOSED."""
        with self._pool.connection() as connection:
            self._lock(connection, number)
            anomaly = self._read(connection, number)
            if anomaly.state == "CLOSED":
                raise ChangeRefused(f"{anomaly_name(number)} is CLOSED; reopen it to edit it")
            connection.execute(
                "UPDATE anomaly SET title = %s, description = %s, changed_at = %s "
                "WHERE number = %s",
                (
                    title or anomaly.title,
                    anomaly.description if description is None else description,
                    at,
                    number,
                ),
            )
            return self._read(connection, number)

    def change_state(
        self,
        number: int,
        state: AnomalyState,
        resolution: str | None,
        at: datetime,
        *,
        by: MadeBy | None,
    ) -> Anomaly:
        """Move the Anomaly to `state` and log it.

        Raises ChangeRefused for a change the rules don't allow, and NeedsResolution for CLOSED
        without one.
        """
        with self._pool.connection() as connection:
            anomaly = self._lock(connection, number)
            if state not in _ALLOWED[anomaly.state]:
                raise ChangeRefused(
                    f"{anomaly_name(number)} is {anomaly.state}; it can't become {state}"
                )
            if state == "CLOSED" and not resolution:
                raise NeedsResolution("Closing needs a resolution")
            resolved = resolution if state == "CLOSED" else None
            connection.execute(
                "UPDATE anomaly SET state = %s, resolution = %s, changed_at = %s WHERE number = %s",
                (state, resolved, at, number),
            )
            line = {
                "INVESTIGATING": "INVESTIGATING",
                "CLOSED": f"CLOSED · {resolved}",
                "OPEN": "reopened",
            }[state]
            self._record_change(connection, number, state, resolved, at, line, by)
            return self._read(connection, number)

    def add_view(self, number: int, view: NewView, at: datetime, *, by: MadeBy | None) -> Anomaly:
        """Save a Telemetry view on the Anomaly; raises AnomalyNotFound."""
        with self._pool.connection() as connection:
            self._lock(connection, number)
            _add_view(connection, number, view, at, by)
            return self._read(connection, number)

    def add_link(self, number: int, link: NewLink, at: datetime, *, by: MadeBy | None) -> Anomaly:
        """Link an alarm, entry or run; the same link again does nothing. Raises AnomalyNotFound."""
        with self._pool.connection() as connection:
            self._lock(connection, number)
            _add_link(connection, number, link, at, by)
            return self._read(connection, number)

    def _record_change(
        self,
        connection: Connection,
        number: int,
        state: AnomalyState,
        resolution: str | None,
        at: datetime,
        line: str,
        by: MadeBy | None,
    ) -> None:
        row = connection.execute(
            "INSERT INTO anomaly_change (anomaly_number, at, state, resolution, by_account, "
            "by_role) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (number, at, state, resolution, *kept(by)),
        ).fetchone()
        assert row is not None
        write_automatic(
            connection,
            AutomaticEntry(
                mission=self._mission,
                at=at,
                kind="anomaly",
                text=f"{anomaly_name(number)} {line}",
                subject_kind="anomaly",
                subject_id=str(number),
                source_key=f"anomaly-change:{row[0]}",
                by=by,
            ),
        )

    def _lock(self, connection: Connection, number: int) -> AnomalySummary:
        """Lock the Anomaly against a racing change and return it; raises AnomalyNotFound."""
        with connection.cursor(row_factory=class_row(AnomalySummary)) as cursor:
            cursor.execute(
                f"SELECT {_SUMMARY_COLUMNS} FROM anomaly "
                "WHERE number = %s AND mission = %s FOR UPDATE",
                (number, self._mission),
            )
            anomaly = cursor.fetchone()
        if anomaly is None:
            raise AnomalyNotFound(f"There is no {anomaly_name(number)}")
        return anomaly

    def _read(self, connection: Connection, number: int) -> Anomaly:
        row = connection.execute(
            "SELECT number, title, state, opened_at, changed_at, description, resolution "
            "FROM anomaly WHERE number = %s AND mission = %s",
            (number, self._mission),
        ).fetchone()
        if row is None:
            raise AnomalyNotFound(f"There is no {anomaly_name(number)}")
        with connection.cursor(row_factory=class_row(TelemetryView)) as cursor:
            cursor.execute(
                'SELECT id, parameter, start, "end", added_at FROM anomaly_view '
                "WHERE anomaly_number = %s ORDER BY id",
                (number,),
            )
            views = cursor.fetchall()
        with connection.cursor(row_factory=class_row(AnomalyLink)) as cursor:
            cursor.execute(
                "SELECT id, kind, target, label, added_at FROM anomaly_link "
                "WHERE anomaly_number = %s ORDER BY id",
                (number,),
            )
            links = cursor.fetchall()
        with connection.cursor(row_factory=class_row(StateChange)) as cursor:
            cursor.execute(
                f"SELECT at, state, resolution, {made_by()} FROM anomaly_change "
                "WHERE anomaly_number = %s ORDER BY id",
                (number,),
            )
            changes = cursor.fetchall()
        number, title, state, opened_at, changed_at, description, resolution = row
        return Anomaly(
            number=number,
            title=title,
            state=state,
            opened_at=opened_at,
            changed_at=changed_at,
            mission=self._mission,
            description=description,
            resolution=resolution,
            views=views,
            links=links,
            changes=changes,
        )


def _add_view(
    connection: Connection, number: int, view: NewView, at: datetime, by: MadeBy | None
) -> None:
    connection.execute(
        'INSERT INTO anomaly_view (anomaly_number, parameter, start, "end", added_at, '
        "by_account, by_role) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (number, view.parameter, view.start, view.end, at, *kept(by)),
    )


def _add_link(
    connection: Connection, number: int, link: NewLink, at: datetime, by: MadeBy | None
) -> None:
    connection.execute(
        "INSERT INTO anomaly_link (anomaly_number, kind, target, label, added_at, by_account, "
        "by_role) VALUES (%s, %s, %s, %s, %s, %s, %s) "
        "ON CONFLICT ON CONSTRAINT anomaly_link_once DO NOTHING",
        (number, link.kind, link.target, link.label, at, *kept(by)),
    )
