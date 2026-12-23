"""Sessions (D43): who is signed in, in which browser, and until when."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from psycopg import Connection
from psycopg_pool import ConnectionPool

from thrax.accounts.accounts import ACCOUNT_COLUMNS, Account, account_of_row
from thrax.accounts.rules import Role
from thrax.accounts.tokens import new_token, token_hash

LASTS = timedelta(days=7)
UNUSED_ENDS_AFTER = timedelta(hours=12)
"""An open screen asks every few seconds, so only a closed Thrax leaves a session unused."""

KEPT_AFTER_ITS_END = timedelta(days=30)

_NOTED_EVERY = timedelta(minutes=1)
"""How often a session's last use is written: every request would be many writes a second."""

_SYSTEMS = (
    ("Windows", "Windows"),
    ("Android", "Android"),
    ("iPhone", "iOS"),
    ("iPad", "iOS"),
    ("Mac OS X", "macOS"),
    ("Linux", "Linux"),
)
# In this order: Edge and Opera also call themselves Chrome, and Chrome calls itself Safari.
_BROWSERS = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)


def browser_name(user_agent: str) -> str:
    """Name a browser and its system, "Firefox on Linux", and keep nothing else about it."""
    browser = next((name for mark, name in _BROWSERS if mark in user_agent), "Unknown browser")
    system = next((name for mark, name in _SYSTEMS if mark in user_agent), None)
    return browser if system is None else f"{browser} on {system}"


@dataclass(frozen=True)
class SignedIn:
    """Who a session is of, and the role they act as in it."""

    account: Account
    role: Role
    session: UUID


def acting_role(account: Account, chosen: str | None) -> Role:
    """Return the role a session acts as: the one chosen in it while the account holds it.

    Otherwise the first it holds, so a role taken away is gone at the next request.
    """
    if chosen is not None and Role(chosen) in account.roles:
        return Role(chosen)
    return next(iter(account.roles), Role.VIEWER)


def end_sessions(
    connection: Connection, account: UUID, at: datetime, keep: UUID | None = None
) -> None:
    """End every session of `account`, but the one to `keep`."""
    connection.execute(
        "UPDATE session SET ended_at = %s "
        "WHERE account_id = %s AND ended_at IS NULL AND id IS DISTINCT FROM %s::uuid",
        (at, account, keep),
    )


def start_session(connection: Connection, account: UUID, browser: str, at: datetime) -> str:
    """Start a session, and return the token that proves it, which isn't kept."""
    token = new_token()
    connection.execute(
        "INSERT INTO session (account_id, token_hash, browser, started_at, last_used_at) "
        "VALUES (%s, %s, %s, %s, %s)",
        (account, token_hash(token), browser, at, at),
    )
    return token


class Sessions:
    """The sessions in PostgreSQL, looked up for every request."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def start(self, account: UUID, browser: str, at: datetime) -> str:
        """Start a session of `account`, and return its token."""
        with self._pool.connection() as connection:
            return start_session(connection, account, browser, at)

    def signed_in(self, token: str | None, at: datetime) -> SignedIn | None:
        """Return whose session `token` proves, and note its use; None if it has ended."""
        if not token:
            return None
        hashed = token_hash(token)
        with self._pool.connection() as connection:
            row = connection.execute(
                f"SELECT {ACCOUNT_COLUMNS}, session.id, acting_role FROM session "
                "JOIN account ON account.id = account_id "
                "WHERE token_hash = %s AND ended_at IS NULL AND active "
                "AND started_at > %s AND last_used_at > %s",
                (hashed, at - LASTS, at - UNUSED_ENDS_AFTER),
            ).fetchone()
            if row is None:
                return None
            connection.execute(
                "UPDATE session SET last_used_at = %s WHERE token_hash = %s AND last_used_at < %s",
                (at, hashed, at - _NOTED_EVERY),
            )
        account = account_of_row(row)
        return SignedIn(account, acting_role(account, row[-1]), row[-2])

    def act_as(self, token: str, role: Role) -> None:
        """Act as `role` in the session `token` proves, from its next request on."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE session SET acting_role = %s WHERE token_hash = %s",
                (role, token_hash(token)),
            )

    def end(self, token: str, at: datetime) -> None:
        """End the session `token` proves; one that has ended stays as it is."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE session SET ended_at = %s WHERE token_hash = %s AND ended_at IS NULL",
                (at, token_hash(token)),
            )

    def forget_old(self, at: datetime) -> None:
        """Delete the sessions that ended more than 30 days ago, in whichever way."""
        before = at - KEPT_AFTER_ITS_END
        with self._pool.connection() as connection:
            connection.execute(
                "DELETE FROM session WHERE ended_at < %s OR started_at < %s OR last_used_at < %s",
                (before, before - LASTS, before - UNUSED_ENDS_AFTER),
            )
