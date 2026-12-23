"""Who changed what in Yamcs: released or removed a Command, acknowledged or shelved an alarm.

Yamcs has no accounts, so its own history can't say. Who queued a Command is in the Command's
origin instead, which Yamcs keeps with it.
"""

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Literal, LiteralString

from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.made_by import MadeBy
from thrax.ops.logbook import LIVE
from thrax.ops.made_by_columns import kept, made_by
from thrax.ops.yamcs_client import ActiveAlarm, AlarmAction, AlarmRecord, YamcsRefused

type YamcsAction = AlarmAction | Literal["release", "remove"]

NEWEST = 500
"""How many one read returns: far more than the screens' week of alarms and day of Commands."""

_COLUMNS = f"id, mission, action, command_id, alarm_name, alarm_seq_num, at, {made_by()}"


class YamcsChange(BaseModel):
    """One change someone made in Yamcs, to a Command or to an alarm."""

    id: int
    mission: str
    action: YamcsAction
    command_id: str | None
    alarm_name: str | None
    alarm_seq_num: int | None
    at: datetime
    """On the mission's clock."""
    by: MadeBy | None


class YamcsChanges:
    """One mission's changes in PostgreSQL."""

    def __init__(
        self, pool: ConnectionPool, mission: str = LIVE, *, reads: Sequence[str] | None = None
    ) -> None:
        """Read and write `mission`'s changes through `pool`, whose database is at head.

        With `reads`, the newest are those missions' together.
        """
        self._pool = pool
        self._mission = mission
        self._reads = [mission] if reads is None else list(reads)

    @contextmanager
    def of_command(
        self,
        command_id: str,
        action: Literal["release", "remove"],
        *,
        at: datetime,
        by: MadeBy | None,
    ) -> Generator[None]:
        """Keep who releases or removes a Command, while the body asks Yamcs to."""
        with self._keeping(action, (command_id, None, None), at, by):
            yield

    @contextmanager
    def of_alarm(
        self, alarm: ActiveAlarm, action: AlarmAction, *, at: datetime, by: MadeBy | None
    ) -> Generator[int]:
        """Keep who changes an alarm, while the body asks Yamcs to; give the change's id."""
        with self._keeping(action, (None, alarm.name, alarm.seq_num), at, by) as change:
            yield change

    @contextmanager
    def _keeping(
        self,
        action: YamcsAction,
        subject: tuple[str | None, str | None, int | None],
        at: datetime,
        by: MadeBy | None,
    ) -> Generator[int]:
        # Kept first: the Logbook's watcher may read Yamcs's answer before this request has it.
        with self._pool.connection() as connection:
            row = connection.execute(
                "INSERT INTO yamcs_change (mission, action, command_id, alarm_name, "
                "alarm_seq_num, at, by_account, by_role) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (self._mission, action, *subject, at, *kept(by)),
            ).fetchone()
        assert row is not None
        try:
            yield row[0]
        except YamcsRefused:
            with self._pool.connection() as connection:
                connection.execute("DELETE FROM yamcs_change WHERE id = %s", (row[0],))
            raise

    def newest(self) -> list[YamcsChange]:
        """Return the newest changes, newest first."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(YamcsChange)) as cursor,
        ):
            cursor.execute(
                f"SELECT {_COLUMNS} FROM yamcs_change WHERE mission = ANY(%s) "
                "ORDER BY id DESC LIMIT %s",
                (self._reads, NEWEST),
            )
            return cursor.fetchall()

    def who_removed(self, command_id: str) -> MadeBy | None:
        """Return who took a Command out of the next-pass queue; None when nobody is known to."""
        return self._who(
            "action = 'remove' AND command_id = %s ORDER BY id DESC LIMIT 1", (command_id,)
        )

    def who_acknowledged(self, alarm: AlarmRecord) -> MadeBy | None:
        """Return who acknowledged an alarm; None when nobody is known to.

        Yamcs counts a parameter's alarms again after a restart, so of those with its number the
        one nearest to the acknowledgement is meant.
        """
        return self._who(
            "action = 'acknowledge' AND alarm_name = %s AND alarm_seq_num = %s "
            "ORDER BY abs(extract(epoch FROM at - %s)) LIMIT 1",
            (alarm.name, alarm.seq_num, alarm.acknowledged_at),
        )

    def _who(self, condition: LiteralString, params: tuple) -> MadeBy | None:
        with self._pool.connection() as connection:
            row = connection.execute(
                f"SELECT {made_by()} FROM yamcs_change WHERE mission = %s AND {condition}",
                (self._mission, *params),
            ).fetchone()
        return None if row is None or row[0] is None else MadeBy.model_validate(row[0])
