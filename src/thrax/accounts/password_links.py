"""Password links (D44): each lets its holder choose an account's new password, once."""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from psycopg import Connection
from psycopg_pool import ConnectionPool
from pydantic import AwareDatetime, BaseModel

from thrax.accounts.accounts import (
    ACCOUNT_COLUMNS,
    Account,
    NoSuchAccount,
    account_of_row,
    hold_manager,
    write_change,
)
from thrax.accounts.sessions import end_sessions, start_session
from thrax.accounts.tokens import new_token, token_hash

LASTS = timedelta(days=7)
KEPT_AFTER_ITS_END = timedelta(days=30)


class NewLink(BaseModel):
    """A link just made: its secret, which is given out this once, and when it stops working."""

    token: str
    expires_at: AwareDatetime


class LinkEnded(Exception):
    """The link was used, cancelled or replaced, is too old, or never was one."""


class PasswordRefused(Exception):
    """The new password won't do; the message says why, and the link still works."""


def _holder(connection: Connection, token: str, at: datetime) -> tuple[UUID, Account]:
    """Return an open link's id and account, and hold it until the transaction ends."""
    row = connection.execute(
        f"SELECT {ACCOUNT_COLUMNS}, link.id FROM link "
        "JOIN account ON account.id = account_id "
        "WHERE token_hash = %s AND kind = 'password' AND used_at IS NULL "
        "AND cancelled_at IS NULL AND expires_at > %s AND active FOR UPDATE OF link",
        (token_hash(token), at),
    ).fetchone()
    if row is None:
        raise LinkEnded
    return row[-1], account_of_row(row)


def _make(connection: Connection, account: UUID, by: UUID | None, at: datetime) -> NewLink:
    """Make a link for `account`, ending its earlier ones."""
    token = new_token()
    connection.execute(
        "UPDATE link SET cancelled_at = %s "
        "WHERE account_id = %s AND used_at IS NULL AND cancelled_at IS NULL",
        (at, account),
    )
    connection.execute(
        "INSERT INTO link (kind, token_hash, account_id, made_by, made_at, expires_at) "
        "VALUES ('password', %s, %s, %s, %s, %s)",
        (token_hash(token), account, by, at, at + LASTS),
    )
    write_change(connection, at, "password-link-made", account, by)
    return NewLink(token=token, expires_at=at + LASTS)


class PasswordLinks:
    """The password links in PostgreSQL. A link's token is given out once and not kept."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def make(self, username: str, at: datetime) -> str:
        """Make a link on the computer running Thrax; return its token. Raises NoSuchAccount."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT id FROM account WHERE username = %s AND active FOR UPDATE", (username,)
            ).fetchone()
            if row is None:
                raise NoSuchAccount(f"No active account has the username {username}.")
            return _make(connection, row[0], None, at).token

    def make_for(self, account: UUID, by: UUID, at: datetime) -> NewLink:
        """Make a link as the Account manager `by`; raises NotAnAccountManager or NoSuchAccount."""
        with self._pool.connection() as connection:
            hold_manager(connection, by)
            row = connection.execute(
                "SELECT id FROM account WHERE id = %s AND active FOR UPDATE", (account,)
            ).fetchone()
            if row is None:
                raise NoSuchAccount("No active account has that id.")
            return _make(connection, account, by, at)

    def account_of(self, token: str, at: datetime) -> Account:
        """Return whose password the link changes; raises LinkEnded."""
        with self._pool.connection() as connection:
            return _holder(connection, token, at)[1]

    def use(
        self,
        token: str,
        hash_for: Callable[[Account], str],
        browser: str,
        at: datetime,
    ) -> tuple[Account, str]:
        """Give the account the hash `hash_for` returns, and end the link and every session.

        Returns the account and the token of a new session. Raises LinkEnded, and lets through
        what `hash_for` raises, which leaves the link as it was.
        """
        with self._pool.connection() as connection:
            link, account = _holder(connection, token, at)
            password_hash = hash_for(account)
            connection.execute("UPDATE link SET used_at = %s WHERE id = %s", (at, link))
            connection.execute(
                "UPDATE account SET password_hash = %s WHERE id = %s", (password_hash, account.id)
            )
            end_sessions(connection, account.id, at)
            write_change(connection, at, "password-changed", account.id, account.id)
            return account, start_session(connection, account.id, browser, at)

    def forget_old(self, at: datetime) -> None:
        """Delete the links that were used, cancelled or ran out more than 30 days ago."""
        before = at - KEPT_AFTER_ITS_END
        with self._pool.connection() as connection:
            connection.execute(
                "DELETE FROM link WHERE least(used_at, cancelled_at, expires_at) < %s", (before,)
            )
