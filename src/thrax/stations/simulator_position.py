"""The Simulator's `/position`: where BALKAN-2-SIM truly is."""

import time
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx2

from thrax.astro.propagation import TemeState
from thrax.astro.vector import Vector


@dataclass(frozen=True)
class PositionReading:
    """The true TEME state at a Sim Clock time, or None when the Simulator has no orbit."""

    utc: datetime
    teme: TemeState | None
    imager_axis: Vector | None = None
    """Where -Z points in TEME; None from a Simulator that doesn't say."""


class SimulatorPosition:
    """Reads the Simulator's `/position`; after a failure it waits before asking again.

    The pause matters because the timeout doesn't cover the name lookup: Docker takes about 4 s
    to say a stopped service doesn't exist.
    """

    def __init__(self, url: str, *, timeout_s: float = 0.5, retry_after_s: float = 10) -> None:
        """Read the position at `url`."""
        self._url = url
        self._timeout_s = timeout_s
        self._retry_after_s = retry_after_s
        self._next_try = 0.0

    def read(self) -> PositionReading | None:
        """Return the Simulator's answer, or None when it is down or answers nonsense."""
        if time.monotonic() < self._next_try:
            return None
        try:
            response = httpx2.get(self._url, timeout=self._timeout_s)
            response.raise_for_status()
            answer = response.json()
            utc = datetime.fromisoformat(answer["utc"]).astimezone(UTC)
            if answer["kind"] == "no_orbit_data":
                return PositionReading(utc=utc, teme=None)
            x, y, z = (float(value) for value in answer["teme_km"])
            vx, vy, vz = (float(value) for value in answer["teme_km_per_s"])
            axis = answer.get("imager_axis_teme")
            imager_axis = None if axis is None else Vector(*(float(value) for value in axis))
        except httpx2.HTTPError, ValueError, KeyError, TypeError:
            self._next_try = time.monotonic() + self._retry_after_s
            return None
        return PositionReading(
            utc=utc,
            teme=TemeState(position_km=Vector(x, y, z), velocity_km_per_s=Vector(vx, vy, vz)),
            imager_axis=imager_axis,
        )
