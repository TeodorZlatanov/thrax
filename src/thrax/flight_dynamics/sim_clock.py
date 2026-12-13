"""Flight Dynamics' view of the Sim Clock, read from the Simulator over HTTP."""

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol

import httpx2

type ClockSource = Literal["sim", "fallback"]
"""Where a Sim Clock time came from: the Simulator, or Flight Dynamics' own UTC."""


@dataclass(frozen=True)
class ClockTime:
    """A Sim Clock time, and whether it came from the Simulator or Flight Dynamics' own UTC."""

    utc: datetime
    source: ClockSource


class SimClockSource(Protocol):
    """Where Flight Dynamics gets the time: the Simulator in production, a fake in tests."""

    def read(self) -> ClockTime:
        """Return the current Sim Clock time; never raises."""
        ...

    def retry_now(self) -> None:
        """Ask the Simulator at the next read, however lately it failed to answer."""
        ...


def _fallback() -> ClockTime:
    return ClockTime(utc=datetime.now(UTC), source="fallback")


class SimulatorClock:
    """The Simulator's `/clock`, with Flight Dynamics' own UTC when the Simulator doesn't answer."""

    def __init__(self, url: str, *, timeout_s: float = 0.3, retry_after_s: float = 10) -> None:
        """Read the clock at `url`; after a failure, use the fallback for `retry_after_s` seconds.

        The pause matters because the timeout doesn't cover the name lookup: Docker takes about
        4 s to say a stopped service doesn't exist, which would stall every once-a-second read.
        """
        self._url = url
        self._timeout_s = timeout_s
        self._retry_after_s = retry_after_s
        self._next_try = 0.0

    def retry_now(self) -> None:
        """Ask the Simulator at the next read, cutting short the pause after a failure."""
        self._next_try = 0.0

    def read(self) -> ClockTime:
        """Return the Simulator's time, or the fallback when it is down or answers nonsense."""
        if time.monotonic() < self._next_try:
            return _fallback()
        try:
            response = httpx2.get(self._url, timeout=self._timeout_s)
            response.raise_for_status()
            utc = datetime.fromisoformat(response.json()["utc"])
            if utc.tzinfo is None:
                raise ValueError("The Sim Clock reading has no time zone")
        except httpx2.HTTPError, ValueError, KeyError, TypeError:
            self._next_try = time.monotonic() + self._retry_after_s
            return _fallback()
        return ClockTime(utc=utc.astimezone(UTC), source="sim")
