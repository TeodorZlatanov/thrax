"""Which stations can hear BALKAN-2-SIM, and which Frames reach Yamcs because of it."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.frames import teme_to_earth_fixed
from thrax.astro.look_angles import look_angles
from thrax.astro.vector import Vector
from thrax.ground_stations.catalogue import GroundStation

POSITION_GOOD_FOR = timedelta(seconds=3)
"""How long a position stays usable; after that, with no newer one, nothing is forwarded."""


@dataclass(frozen=True)
class StationInView:
    """A station with the spacecraft above its elevation mask."""

    station: GroundStation
    elevation_deg: float


@dataclass(frozen=True)
class ForwardedFrame:
    """When the last Frame was forwarded, and through which station."""

    utc: datetime
    station: GroundStation


class GroundStationEmulator:
    """Forwards a Frame to mission control only while a station has the spacecraft in view.

    This is the Stage 5 rule: above the elevation mask means heard. The station a Frame comes
    "via" is the one with the spacecraft highest in its sky.
    """

    def __init__(
        self, stations: Sequence[GroundStation], forward: Callable[[bytes], object]
    ) -> None:
        """Watch `stations`, and pass the Frames they hear to `forward`."""
        self._stations = stations
        self._forward = forward
        self._position_at: datetime | None = None
        self._in_view: list[StationInView] = []
        self._last_forwarded: ForwardedFrame | None = None

    def update_position(self, utc: datetime, teme_km: Vector | None) -> None:
        """Take the spacecraft's true position at `utc`; None when the Simulator has none."""
        if teme_km is None:
            self._position_at, self._in_view = None, []
            return
        earth_fixed = teme_to_earth_fixed(teme_km, utc)
        in_view = []
        for station in self._stations:
            elevation = look_angles(station.position(), earth_fixed).elevation_deg
            if elevation > station.elevation_mask.degrees:
                in_view.append(StationInView(station=station, elevation_deg=elevation))
        self._position_at = utc
        self._in_view = sorted(in_view, key=lambda seen: seen.elevation_deg, reverse=True)

    def in_view(self, now: datetime) -> list[StationInView]:
        """Return the stations in view, highest first; none when the position is too old."""
        if self._position_at is None or now - self._position_at > POSITION_GOOD_FOR:
            return []
        return list(self._in_view)

    def receive(self, frame: bytes, now: datetime) -> bool:
        """Forward a Frame from the spacecraft if a station hears it; return whether one did."""
        in_view = self.in_view(now)
        if not in_view:
            return False
        self._forward(frame)
        self._last_forwarded = ForwardedFrame(utc=now, station=in_view[0].station)
        return True

    @property
    def last_forwarded(self) -> ForwardedFrame | None:
        """The last Frame forwarded, or None since the emulator started."""
        return self._last_forwarded
