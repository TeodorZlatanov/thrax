"""The gate: whether a request may go on to a service, decided before any service sees it."""

from typing import Literal

READING = frozenset({"GET", "HEAD", "OPTIONS"})

type Verdict = Literal["let through", "sign in first", "from elsewhere"]


def from_elsewhere(method: str, origin: str | None, own_addresses: frozenset[str]) -> bool:
    """Whether another site is behind the request.

    A browser names the site for every change and every WebSocket. `SameSite` cookies aren't
    enough alone: to them, every port of `localhost` is the same site.
    """
    if origin is None:
        return method not in READING
    return origin not in own_addresses


def verdict(
    method: str, origin: str | None, own_addresses: frozenset[str], *, signed_in: bool
) -> Verdict:
    """Decide on a request to any service but this one."""
    if from_elsewhere(method, origin, own_addresses):
        return "from elsewhere"
    return "let through" if signed_in else "sign in first"
