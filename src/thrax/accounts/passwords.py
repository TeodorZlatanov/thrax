"""Passwords: what one must be, and checking one against its Argon2id hash."""

from threading import BoundedSemaphore

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

SHORTEST = 12
LONGEST = 128

CHECKS_AT_ONCE = 4
"""One check takes 64 MiB, so many at once could use up the computer's memory."""


def password_problem(password: str, username: str) -> str | None:
    """Say what is wrong with a new password for `username`; None when it will do."""
    if len(password) < SHORTEST:
        return f"Use at least {SHORTEST} characters."
    if len(password) > LONGEST:
        return f"Use at most {LONGEST} characters."
    lowered = password.lower()
    if username.lower() in lowered or "thrax" in lowered:
        return 'Leave your username and "thrax" out of it.'
    return None


class Passwords:
    """Hashes passwords, and checks one as slowly for an account that doesn't exist."""

    def __init__(self, hasher: PasswordHasher | None = None) -> None:
        """Hash with `hasher` (none: Argon2id at its library's recommended settings)."""
        self._hasher = hasher or PasswordHasher()
        self._turn = BoundedSemaphore(CHECKS_AT_ONCE)
        self._nobodys = self._hasher.hash("no account has this password")

    def hash(self, password: str) -> str:
        """Return the hash to keep of `password`."""
        with self._turn:
            return self._hasher.hash(password)

    def matches(self, password: str, kept: str | None) -> bool:
        """Whether `password` is the one `kept` was made from; None costs the same and fails."""
        with self._turn:
            try:
                self._hasher.verify(kept or self._nobodys, password)
            except VerificationError, InvalidHashError:
                return False
        return kept is not None
