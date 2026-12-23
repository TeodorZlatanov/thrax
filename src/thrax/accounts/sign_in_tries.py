"""The tries to sign in, counted per username so a password can't be guessed."""

import hashlib
from datetime import datetime, timedelta

from psycopg_pool import ConnectionPool

AT_MOST = 10
WITHIN = timedelta(minutes=15)


def _username_hash(username: str) -> bytes:
    # People type their password into the wrong field, so what was typed is never kept.
    return hashlib.sha256(username.encode()).digest()


class SignInTries:
    """The tries of the last 15 minutes, whether or not an account has the username."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Read and write through `pool`, whose database has the schema at head."""
        self._pool = pool

    def take(self, username: str, at: datetime) -> int | datetime:
        """Count a try before its password is checked, and return how many that makes.

        With none left it isn't counted, and the answer is when the next one is allowed.
        """
        hashed = _username_hash(username)
        with self._pool.connection() as connection:
            # One at a time for each username, so tries sent together are all counted.
            connection.execute(
                "SELECT pg_advisory_xact_lock(%s)",
                (int.from_bytes(hashed[:8], signed=True),),
            )
            rows = connection.execute(
                "SELECT at FROM sign_in_try WHERE username_hash = %s AND at > %s ORDER BY at",
                (hashed, at - WITHIN),
            ).fetchall()
            if len(rows) >= AT_MOST:
                return rows[-AT_MOST][0] + WITHIN
            connection.execute(
                "INSERT INTO sign_in_try (username_hash, at) VALUES (%s, %s)", (hashed, at)
            )
        return len(rows) + 1

    def forget(self, username: str) -> None:
        """Forget a username's tries, once its password was right."""
        with self._pool.connection() as connection:
            connection.execute(
                "DELETE FROM sign_in_try WHERE username_hash = %s", (_username_hash(username),)
            )

    def forget_old(self, at: datetime) -> None:
        """Delete the tries too old to count."""
        with self._pool.connection() as connection:
            connection.execute("DELETE FROM sign_in_try WHERE at <= %s", (at - WITHIN,))
