"""Invitations (D44): each lets its holder make one account, with the access it was made with."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from psycopg import Connection
from psycopg.errors import UniqueViolation
from psycopg_pool import ConnectionPool
from pydantic import AwareDatetime, BaseModel

from thrax.accounts.accounts import (
    ACCOUNT_COLUMNS,
    Access,
    Account,
    access_of_row,
    account_of_row,
    hold_manager,
    write_change,
)
from thrax.accounts.password_links import LASTS, LinkEnded, NewLink
from thrax.accounts.sessions import start_session
from thrax.accounts.tokens import new_token, token_hash

_OPEN = "kind = 'invitation' AND used_at IS NULL AND cancelled_at IS NULL AND expires_at > %s"


class UsernameTaken(Exception):
    """Another account has that username."""


class Invitation(BaseModel):
    """An invitation still waiting to be used."""

    id: UUID
    access: Access
    made_by: str | None
    """The name of who made it; None once they were erased."""
    made_at: AwareDatetime
    expires_at: AwareDatetime


def _holder(connection: Connection, token: str, at: datetime) -> tuple[UUID, str | None, Access]:
    """Return an open invitation's id, who made it and its access; hold it to the end."""
    row = connection.execute(
        "SELECT link.is_operator, link.is_instructor, link.manages_accounts, link.id, maker.name "
        "FROM link LEFT JOIN account maker ON maker.id = made_by "
        f"WHERE token_hash = %s AND {_OPEN} FOR UPDATE OF link",
        (token_hash(token), at),
    ).fetchone()
    if row is None:
        raise LinkEnded
    return row[3], row[4], access_of_row(row)


class Invitations:
    """The invitations in PostgreSQL. An invitation's token is given out once and not kept."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def make(self, by: UUID, access: Access, at: datetime) -> NewLink:
        """Make an invitation to an account with `access`. Raises NotAnAccountManager."""
        token = new_token()
        with self._pool.connection() as connection:
            hold_manager(connection, by)
            connection.execute(
                "INSERT INTO link (kind, token_hash, is_operator, is_instructor, "
                "manages_accounts, made_by, made_at, expires_at) "
                "VALUES ('invitation', %s, %s, %s, %s, %s, %s, %s)",
                (token_hash(token), *access.columns, by, at, at + LASTS),
            )
            write_change(connection, at, "invitation-made", None, by, access)
        return NewLink(token=token, expires_at=at + LASTS)

    def cancel(self, by: UUID, invitation: UUID, at: datetime) -> None:
        """End an invitation; one that has ended already stays as it is."""
        with self._pool.connection() as connection:
            hold_manager(connection, by)
            row = connection.execute(
                f"UPDATE link SET cancelled_at = %s WHERE id = %s AND {_OPEN} "
                "RETURNING is_operator, is_instructor, manages_accounts",
                (at, invitation, at),
            ).fetchone()
            if row is not None:
                write_change(connection, at, "invitation-cancelled", None, by, access_of_row(row))

    def waiting(self, at: datetime) -> list[Invitation]:
        """Return the open invitations, the newest first."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT link.is_operator, link.is_instructor, link.manages_accounts, link.id, "
                "maker.name, made_at, expires_at "
                "FROM link LEFT JOIN account maker ON maker.id = made_by "
                f"WHERE {_OPEN} ORDER BY made_at DESC, link.id",
                (at,),
            ).fetchall()
        return [
            Invitation(
                id=row[3],
                access=access_of_row(row),
                made_by=row[4],
                made_at=row[5],
                expires_at=row[6],
            )
            for row in rows
        ]

    def look(self, token: str, at: datetime) -> tuple[str | None, Access]:
        """Return who made the invitation and what it gives, unused; raises LinkEnded."""
        with self._pool.connection() as connection:
            return _holder(connection, token, at)[1:]

    def use(
        self,
        token: str,
        name: str,
        username: str,
        password_hash: Callable[[], str],
        browser: str,
        at: datetime,
    ) -> tuple[Account, str]:
        """Make the account and end the invitation; return it and the token of a new session.

        Raises LinkEnded, before any password is hashed, and UsernameTaken, which leaves the
        invitation as it was.
        """
        try:
            with self._pool.connection() as connection:
                link, _, access = _holder(connection, token, at)
                row = connection.execute(
                    "INSERT INTO account (name, username, password_hash, is_operator, "
                    "is_instructor, manages_accounts, active, created_at) "
                    f"VALUES (%s, %s, %s, %s, %s, %s, true, %s) RETURNING {ACCOUNT_COLUMNS}",
                    (name, username, password_hash(), *access.columns, at),
                ).fetchone()
                assert row is not None
                account = account_of_row(row)
                connection.execute(
                    "UPDATE link SET used_at = %s, account_id = %s WHERE id = %s",
                    (at, account.id, link),
                )
                write_change(connection, at, "joined", account.id, account.id, access)
                return account, start_session(connection, account.id, browser, at)
        except UniqueViolation:
            raise UsernameTaken from None
