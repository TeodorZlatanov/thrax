"""A Scenario run's Sim Clock, as the Ground Station Emulator keeps it between readings."""

from collections.abc import Callable
from datetime import UTC, datetime

import httpx2


class ScenarioTime:
    """The run's clock from the Scenario Simulator, carried on at its speed between readings.

    The emulator times every Frame, so it can't ask the Simulator each time: it reads the clock
    once a second, with the position, and runs on from that reading at the speed in force. Between
    runs the Simulator is idle, and the time is real UTC.
    """

    def __init__(
        self,
        url: str,
        *,
        real_now: Callable[[], datetime] = lambda: datetime.now(UTC),
        timeout_s: float = 0.3,
    ) -> None:
        """Read the Scenario Simulator's clock at `url`, such as `http://scenario-sim:8001/clock`."""
        self._url = url
        self._real_now = real_now
        self._timeout_s = timeout_s
        self._reading: tuple[datetime, datetime, int] | None = None
        """The real time of the last reading, the Scenario time it gave, and the speed in force."""

    def refresh(self) -> None:
        """Read the clock again; a Simulator that doesn't answer leaves the last reading."""
        try:
            response = httpx2.get(self._url, timeout=self._timeout_s)
            response.raise_for_status()
            body = response.json()
            if body["mode"] == "idle":
                self._reading = None
                return
            self._reading = (
                self._real_now(),
                datetime.fromisoformat(body["utc"]),
                int(body["speed_in_force"]),
            )
        except httpx2.HTTPError, ValueError, KeyError, TypeError:
            return

    def now(self) -> datetime:
        """Return the run's time now, or real UTC between runs."""
        if self._reading is None:
            return self._real_now()
        read_at, scenario, speed = self._reading
        return scenario + (self._real_now() - read_at) * speed
