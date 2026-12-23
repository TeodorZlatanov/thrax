"""The gate: whether a request may go on to a service, decided before any service sees it."""

from thrax.accounts.rules import READING


def from_elsewhere(method: str, origin: str | None, own_addresses: frozenset[str]) -> bool:
    """Whether another site is behind the request.

    A browser names the site for every change and every WebSocket. `SameSite` cookies aren't
    enough alone: to them, every port of `localhost` is the same site.
    """
    if origin is None:
        return method not in READING
    return origin not in own_addresses
