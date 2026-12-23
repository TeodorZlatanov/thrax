"""Accounts (D42) and the list of changes to them (D45), in PostgreSQL."""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from psycopg import Connection
from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.accounts.rules import Role

type ChangeKind = Literal[
    "created", "password-link-made", "password-changed", "roles-changed", "locked"
]

_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{1,31}")


class Account(BaseModel):
    """Someone who may sign in."""

    id: UUID
    name: str
    username: str
    active: bool
    is_operator: bool
    is_instructor: bool

    @property
    def roles(self) -> list[Role]:
        """The roles it holds beside Viewer, which everyone is, the one to start with first."""
        held = {Role.OPERATOR: self.is_operator, Role.INSTRUCTOR: self.is_instructor}
        return [role for role, holds in held.items() if holds]


ACCOUNT_COLUMNS = "account.id, name, username, active, is_operator, is_instructor"
"""An Account's columns, in its order, so a row that starts with them can be read as one."""


def account_of_row(row: Sequence[Any]) -> Account:
    """Read the account a row starts with, selected as ACCOUNT_COLUMNS."""
    return Account(**dict(zip(Account.model_fields, row, strict=False)))


class NoSuchAccount(Exception):
    """No active account has that username."""


class FirstAccountExists(Exception):
    """An account exists already, so none can be made without an invitation."""


def plain_username(typed: str) -> str:
    """Return a username as it is kept: no spaces around it, and in lower case."""
    return typed.strip().lower()


def username_problem(username: str) -> str | None:
    """Say what is wrong with a new username; None when it will do."""
    if _USERNAME.fullmatch(username):
        return None
    return "Use 2 to 32 letters, digits, dots, dashes or underscores."


def write_change(
    connection: Connection, at: datetime, kind: ChangeKind, account: UUID, by: UUID | None
) -> None:
    """Add to the list of account changes; `by` is None when nobody signed in did it."""
    connection.execute(
        "INSERT INTO account_change (at, by_account_id, account_id, kind) VALUES (%s, %s, %s, %s)",
        (at, by, account, kind),
    )


class Accounts:
    """The accounts in PostgreSQL. A password's hash is read only to check a password."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def any(self) -> bool:
        """Whether an account was ever made; one that was erased counts."""
        with self._pool.connection() as connection:
            return connection.execute("SELECT 1 FROM account LIMIT 1").fetchone() is not None

    def create_first(self, name: str, username: str, password_hash: str, at: datetime) -> Account:
        """Make the first account, with every role; raises FirstAccountExists if there is one."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(Account)) as cursor,
        ):
            # Two browsers on the empty form can't both make the first one.
            cursor.execute("LOCK TABLE account IN EXCLUSIVE MODE")
            cursor.execute(
                "INSERT INTO account (name, username, password_hash, is_operator, is_instructor, "
                "manages_accounts, active, created_at) "
                "SELECT %s, %s, %s, true, true, true, true, %s "
                f"WHERE NOT EXISTS (SELECT 1 FROM account) RETURNING {ACCOUNT_COLUMNS}",
                (name, username, password_hash, at),
            )
            account = cursor.fetchone()
            if account is None:
                raise FirstAccountExists
            write_change(connection, at, "created", account.id, account.id)
        return account

    def with_password(self, username: str) -> tuple[Account, str] | None:
        """Return the active account with this username, and its password's hash."""
        with self._pool.connection() as connection:
            row = connection.execute(
                f"SELECT {ACCOUNT_COLUMNS}, password_hash FROM account "
                "WHERE username = %s AND active",
                (username,),
            ).fetchone()
        return None if row is None else (account_of_row(row), row[-1])

    def set_roles(self, username: str, roles: frozenset[Role], at: datetime) -> None:
        """Give an account exactly `roles`; everyone stays a Viewer. Raises NoSuchAccount."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "UPDATE account SET is_operator = %s, is_instructor = %s "
                "WHERE username = %s AND active RETURNING id",
                (Role.OPERATOR in roles, Role.INSTRUCTOR in roles, username),
            ).fetchone()
            if row is None:
                raise NoSuchAccount(f"No active account has the username {username}.")
            write_change(connection, at, "roles-changed", row[0], None)
