"""What an Account manager sees and does: everyone's access, and the list of account changes."""

from datetime import datetime
from uuid import UUID

from psycopg import Connection
from psycopg_pool import ConnectionPool
from pydantic import AwareDatetime, BaseModel

from thrax.accounts.accounts import (
    Access,
    ChangeKind,
    access_of_row,
    hold_manager,
    write_change,
)
from thrax.accounts.sessions import end_sessions

CHANGES_AT_ONCE = 50


class Person(BaseModel):
    """Someone with an account, as an Account manager sees them."""

    id: UUID
    name: str
    username: str
    access: Access
    active: bool
    last_seen_at: AwareDatetime | None
    """None for a month without a session, after which their sessions are deleted."""


class Named(BaseModel):
    """Who an account change is by or about; the name is None once they were erased."""

    name: str | None


class AccountChange(BaseModel):
    """One change to an account or a link."""

    id: int
    at: AwareDatetime
    kind: ChangeKind
    by: Named | None
    """None when nobody signed in did it."""
    account: Named | None
    """None for an invitation, which has no account yet."""
    access: Access | None
    """What they hold from then on; None where the change isn't about that."""


class ChangeRefused(Exception):
    """The change can't be made; the message says why."""


class NoSuchPerson(Exception):
    """No account has that id, or it was erased."""


CHANGED_MEANWHILE = "This account changed. Check it and save again."
OWN_ACCOUNT = "Another Account manager has to change yours."
LAST_MANAGER = "Thrax needs an Account manager. Give someone else the permission first."


def _hold(connection: Connection, by: UUID, person: UUID) -> tuple[str, Access, bool]:
    """Return the username, access and active state of the account `by` changes, and hold it.

    Whoever changes accounts manages them, and never changes their own, so one manager is
    always left.
    """
    managers = hold_manager(connection, by)
    if by == person:
        raise ChangeRefused(LAST_MANAGER if managers == 1 else OWN_ACCOUNT)
    row = connection.execute(
        "SELECT is_operator, is_instructor, manages_accounts, username, active FROM account "
        "WHERE id = %s AND erased_at IS NULL FOR UPDATE",
        (person,),
    ).fetchone()
    if row is None:
        raise NoSuchPerson
    return row[3], access_of_row(row), row[4]


def _cancel_links_made_by(connection: Connection, person: UUID, by: UUID, at: datetime) -> None:
    """End the open links `person` made: whoever kept one could still let someone in with it."""
    rows = connection.execute(
        "UPDATE link SET cancelled_at = %s WHERE made_by = %s AND used_at IS NULL "
        "AND cancelled_at IS NULL AND expires_at > %s "
        "RETURNING is_operator, is_instructor, manages_accounts, kind",
        (at, person, at),
    ).fetchall()
    for row in rows:
        if row[3] == "invitation":
            write_change(connection, at, "invitation-cancelled", None, by, access_of_row(row))


class People:
    """The accounts in PostgreSQL, as an Account manager changes them.

    Every change raises NotAnAccountManager when `by` no longer manages accounts, NoSuchPerson,
    or ChangeRefused.
    """

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def all(self) -> list[Person]:
        """Return everyone with an account, by name; an erased account is nobody's."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT is_operator, is_instructor, manages_accounts, account.id, name, username, "
                "active, max(last_used_at) "
                "FROM account LEFT JOIN session ON account_id = account.id "
                "WHERE erased_at IS NULL GROUP BY account.id ORDER BY lower(name), username"
            ).fetchall()
        return [
            Person(
                id=row[3],
                name=row[4],
                username=row[5],
                access=access_of_row(row),
                active=row[6],
                last_seen_at=row[7],
            )
            for row in rows
        ]

    def changes(self, before: int | None) -> list[AccountChange]:
        """Return the newest account changes, or those just older than the one `before`."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT change.is_operator, change.is_instructor, change.manages_accounts, "
                "change.id, at, kind, by_account_id, maker.name, account_id, account.name "
                "FROM account_change change "
                "LEFT JOIN account maker ON maker.id = by_account_id "
                "LEFT JOIN account ON account.id = account_id "
                "WHERE %s::bigint IS NULL OR change.id < %s ORDER BY change.id DESC LIMIT %s",
                (before, before, CHANGES_AT_ONCE),
            ).fetchall()
        return [
            AccountChange(
                id=row[3],
                at=row[4],
                kind=row[5],
                by=None if row[6] is None else Named(name=row[7]),
                account=None if row[8] is None else Named(name=row[9]),
                access=None if row[0] is None else access_of_row(row),
            )
            for row in rows
        ]

    def set_access(
        self, by: UUID, person: UUID, was: Access, becomes: Access, at: datetime
    ) -> None:
        """Give a person exactly `becomes`; refused if what they hold is no longer `was`."""
        with self._pool.connection() as connection:
            _, holds, _ = _hold(connection, by, person)
            if holds != was:
                raise ChangeRefused(CHANGED_MEANWHILE)
            if becomes == holds:
                return
            connection.execute(
                "UPDATE account SET is_operator = %s, is_instructor = %s, manages_accounts = %s "
                "WHERE id = %s",
                (*becomes.columns, person),
            )
            write_change(connection, at, "roles-changed", person, by, becomes)
            if holds.manages_accounts and not becomes.manages_accounts:
                _cancel_links_made_by(connection, person, by, at)

    def deactivate(self, by: UUID, person: UUID, at: datetime) -> None:
        """Shut a person out at once: their sessions end, and so does every link they hold."""
        with self._pool.connection() as connection:
            _, _, active = _hold(connection, by, person)
            if not active:
                raise ChangeRefused(CHANGED_MEANWHILE)
            connection.execute("UPDATE account SET active = false WHERE id = %s", (person,))
            end_sessions(connection, person, at)
            connection.execute(
                "UPDATE link SET cancelled_at = %s "
                "WHERE account_id = %s AND used_at IS NULL AND cancelled_at IS NULL",
                (at, person),
            )
            write_change(connection, at, "deactivated", person, by)
            _cancel_links_made_by(connection, person, by, at)

    def reactivate(self, by: UUID, person: UUID, at: datetime) -> None:
        """Let a deactivated person sign in again, with the access they had."""
        with self._pool.connection() as connection:
            _, access, active = _hold(connection, by, person)
            if active:
                raise ChangeRefused(CHANGED_MEANWHILE)
            connection.execute("UPDATE account SET active = true WHERE id = %s", (person,))
            write_change(connection, at, "reactivated", person, by, access)

    def erase(self, by: UUID, person: UUID, username: str, at: datetime) -> None:
        """Forget who a deactivated account was, for good; only its id is left, for the records.

        `username` is typed again to confirm.
        """
        with self._pool.connection() as connection:
            kept, _, active = _hold(connection, by, person)
            if active:
                raise ChangeRefused("Deactivate the account before you erase it.")
            if username != kept:
                raise ChangeRefused("That isn't this account's username.")
            connection.execute("DELETE FROM session WHERE account_id = %s", (person,))
            connection.execute("DELETE FROM link WHERE account_id = %s", (person,))
            connection.execute(
                "UPDATE account SET name = NULL, username = NULL, password_hash = NULL, "
                "is_operator = false, is_instructor = false, manages_accounts = false, "
                "erased_at = %s WHERE id = %s",
                (at, person),
            )
            write_change(connection, at, "erased", person, by)
