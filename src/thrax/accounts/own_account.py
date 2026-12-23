"""What everyone does with their own account: its name, its password, and where it is signed in."""

from datetime import datetime
from uuid import UUID

from psycopg_pool import ConnectionPool
from pydantic import AwareDatetime, BaseModel

from thrax.accounts.accounts import write_change
from thrax.accounts.sessions import LASTS, UNUSED_ENDS_AFTER, SignedIn, end_sessions


class OpenSession(BaseModel):
    """One place an account is signed in."""

    id: UUID
    browser: str
    started_at: AwareDatetime
    last_used_at: AwareDatetime
    this_browser: bool


class OwnAccount:
    """The account of whoever asks, in PostgreSQL. It can't reach another one."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def rename(self, me: SignedIn, name: str, at: datetime) -> None:
        """Change my name, on every record too, since those keep the account and not the name."""
        with self._pool.connection() as connection:
            connection.execute("UPDATE account SET name = %s WHERE id = %s", (name, me.account.id))
            write_change(connection, at, "name-changed", me.account.id, me.account.id)

    def change_password(self, me: SignedIn, password_hash: str, at: datetime) -> None:
        """Change my password, and end every other session and any password link."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE account SET password_hash = %s WHERE id = %s",
                (password_hash, me.account.id),
            )
            end_sessions(connection, me.account.id, at, keep=me.session)
            connection.execute(
                "UPDATE link SET cancelled_at = %s "
                "WHERE account_id = %s AND used_at IS NULL AND cancelled_at IS NULL",
                (at, me.account.id),
            )
            write_change(connection, at, "password-changed", me.account.id, me.account.id)

    def sessions(self, me: SignedIn, at: datetime) -> list[OpenSession]:
        """Return where I am signed in: this browser first, then the last used."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT id, browser, started_at, last_used_at, id = %s FROM session "
                "WHERE account_id = %s AND ended_at IS NULL "
                "AND started_at > %s AND last_used_at > %s "
                "ORDER BY id = %s DESC, last_used_at DESC",
                (me.session, me.account.id, at - LASTS, at - UNUSED_ENDS_AFTER, me.session),
            ).fetchall()
        return [
            OpenSession(
                id=row[0],
                browser=row[1],
                started_at=row[2],
                last_used_at=row[3],
                this_browser=row[4],
            )
            for row in rows
        ]

    def end_session(self, me: SignedIn, session: UUID, at: datetime) -> None:
        """Sign me out in one place; somebody else's session is left alone."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE session SET ended_at = %s "
                "WHERE id = %s AND account_id = %s AND ended_at IS NULL",
                (at, session, me.account.id),
            )

    def end_other_sessions(self, me: SignedIn, at: datetime) -> None:
        """Sign me out everywhere but here."""
        with self._pool.connection() as connection:
            end_sessions(connection, me.account.id, at, keep=me.session)
