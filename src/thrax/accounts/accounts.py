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
    "created",
    "invitation-made",
    "invitation-cancelled",
    "joined",
    "name-changed",
    "password-link-made",
    "password-changed",
    "roles-changed",
    "deactivated",
    "reactivated",
    "erased",
    "locked",
]

_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{1,31}")


class Access(BaseModel):
    """What an account may do beside looking."""

    is_operator: bool
    is_instructor: bool
    manages_accounts: bool

    @property
    def columns(self) -> tuple[bool, bool, bool]:
        """Its values in the order every table keeps them."""
        return self.is_operator, self.is_instructor, self.manages_accounts


def access_of_row(row: Sequence[Any]) -> Access:
    """Read the access a row starts with: Operator, Instructor, and managing accounts."""
    return Access(is_operator=row[0], is_instructor=row[1], manages_accounts=row[2])


class Account(BaseModel):
    """Someone who may sign in."""

    id: UUID
    name: str
    username: str
    active: bool
    is_operator: bool
    is_instructor: bool
    manages_accounts: bool

    @property
    def roles(self) -> list[Role]:
        """The roles it holds beside Viewer, which everyone is, the one to start with first."""
        held = {Role.OPERATOR: self.is_operator, Role.INSTRUCTOR: self.is_instructor}
        return [role for role, holds in held.items() if holds]


ACCOUNT_COLUMNS = (
    "account.id, account.name, account.username, account.active, "
    "account.is_operator, account.is_instructor, account.manages_accounts"
)
"""An Account's columns, in its order, so a row that starts with them can be read as one."""


def account_of_row(row: Sequence[Any]) -> Account:
    """Read the account a row starts with, selected as ACCOUNT_COLUMNS."""
    return Account(**dict(zip(Account.model_fields, row, strict=False)))


class NoSuchAccount(Exception):
    """No active account has that username."""


class NotAnAccountManager(Exception):
    """Whoever asks for a change to the accounts doesn't manage them, or no longer does."""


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
    connection: Connection,
    at: datetime,
    kind: ChangeKind,
    account: UUID | None,
    by: UUID | None,
    access: Access | None = None,
) -> None:
    """Add to the list of account changes.

    `by` is None when nobody signed in did it, and `account` for an invitation, which has none.
    `access` is what they hold from now on, where the change is about that.
    """
    connection.execute(
        "INSERT INTO account_change (at, by_account_id, account_id, kind, is_operator, "
        "is_instructor, manages_accounts) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (at, by, account, kind, *(access.columns if access else (None, None, None))),
    )


def hold_manager(connection: Connection, by: UUID) -> int:
    """Return how many can manage accounts, and hold them all until the transaction ends.

    Two of them can't take the permission from each other at once. Raises NotAnAccountManager
    when `by` isn't one.
    """
    managers = connection.execute(
        "SELECT id FROM account WHERE manages_accounts AND active ORDER BY id FOR UPDATE"
    ).fetchall()
    if (by,) not in managers:
        raise NotAnAccountManager
    return len(managers)


class Someone(BaseModel):
    """An account as the records name it."""

    id: UUID
    name: str


class Accounts:
    """The accounts in PostgreSQL. A password's hash is read only to check a password."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def any(self) -> bool:
        """Whether an account was ever made; one that was erased counts."""
        with self._pool.connection() as connection:
            return connection.execute("SELECT 1 FROM account LIMIT 1").fetchone() is not None

    def names(self) -> list[Someone]:
        """Return everyone's name, the deactivated ones' too; an erased account has none."""
        with (
            self._pool.connection() as connection,
            connection.cursor(row_factory=class_row(Someone)) as cursor,
        ):
            cursor.execute("SELECT id, name FROM account WHERE erased_at IS NULL")
            return cursor.fetchall()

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
            everything = Access(is_operator=True, is_instructor=True, manages_accounts=True)
            write_change(connection, at, "created", account.id, account.id, everything)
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
