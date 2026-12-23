"""The secrets a browser holds: a session's, and a link's. The database keeps only their hashes."""

import hashlib
import secrets


def new_token() -> str:
    """Return a random secret of 256 bits, safe in a cookie and an address."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> bytes:
    """Return what is stored of `token`. It is random, so a fast hash is enough."""
    return hashlib.sha256(token.encode()).digest()
