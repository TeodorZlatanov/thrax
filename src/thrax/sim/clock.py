"""The Sim Clock: the one time every part of Thrax runs on."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SimClock:
    """The Live Mission's clock, which always runs at real UTC.

    Scenarios get their own clocks that can be paused or sped up; the Live
    Mission's never can, so it stays in step with the real BALKAN-2.
    """

    utc_now: Callable[[], datetime]

    def now(self) -> datetime:
        """Return the current mission time in UTC."""
        return self.utc_now()
