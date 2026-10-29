"""Which stations hear BALKAN-2-SIM, how good each link is, and which Frames reach Yamcs."""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.frames import teme_state_to_earth_fixed
from thrax.astro.link_budget import LinkBudget, Transmitter, link_budget
from thrax.astro.look_angles import LookAngles, look_angles
from thrax.astro.propagation import TemeState
from thrax.astro.range_rate import doppler_shift, range_rate
from thrax.ground_stations.catalogue import GroundStation
from thrax.ground_stations.status import InMaintenance, station_status

POSITION_GOOD_FOR = timedelta(seconds=3)
"""How long a position stays usable; after that, with no newer one, nothing is forwarded."""


@dataclass(frozen=True)
class StationLink:
    """A station in contact: where the spacecraft is in its sky, its link, and its Frames."""

    station: GroundStation
    look_angles: LookAngles
    range_rate_km_per_s: float
    doppler_shift_hz: float
    budget: LinkBudget
    frames_received: int
    frames_lost: int


@dataclass(frozen=True)
class LastPass:
    """A station's last Pass, kept from its LOS until its next AOS."""

    station: GroundStation
    los: datetime
    frames_received: int
    frames_lost: int


@dataclass(frozen=True)
class ForwardedFrame:
    """When the last Frame was forwarded, and through which Prime station."""

    utc: datetime
    station: GroundStation


@dataclass
class _PassCounts:
    frames_received: int = 0
    frames_lost: int = 0


@dataclass(frozen=True)
class _LiveLink:
    station: GroundStation
    look_angles: LookAngles
    range_rate_km_per_s: float
    doppler_shift_hz: float
    budget: LinkBudget


class GroundStationEmulator:
    """Decides, Frame by Frame, which stations decoded it and whether it reaches mission control.

    A station is in contact while the spacecraft is above its elevation mask at a position no
    older than `POSITION_GOOD_FOR`, unless it is in maintenance at that position's time. Each
    station in contact loses a Frame with the probability its Link margin gives. Only the Prime
    station's decoded Frames are forwarded.
    """

    def __init__(
        self,
        stations: Sequence[GroundStation],
        transmitter: Transmitter,
        forward: Callable[[bytes], object],
        draws: random.Random,
    ) -> None:
        """Watch `stations` for `transmitter`, and pass the Prime station's Frames to `forward`.

        `draws` decides each Frame's fate; production seeds it from the system, tests fake it.
        """
        self._stations = stations
        self._transmitter = transmitter
        self._forward = forward
        self._draws = draws
        self._position_at: datetime | None = None
        self._in_contact: list[_LiveLink] = []
        self._prime: _LiveLink | None = None
        self._passes: dict[str, _PassCounts] = {}
        self._last_passes: dict[str, LastPass] = {}
        self._last_forwarded: ForwardedFrame | None = None

    def update_position(self, utc: datetime, teme: TemeState | None) -> None:
        """Take the spacecraft's true position and velocity at `utc`; None when there is none.

        A station's Pass starts at the first position above its mask and ends at the first one
        below it, or the first in a maintenance window. With no position, nothing is in contact
        but no Pass ends.
        """
        if teme is None:
            self._position_at, self._in_contact, self._prime = None, [], None
            return
        earth_fixed = teme_state_to_earth_fixed(teme, utc)
        in_contact = []
        for station in self._stations:
            angles = look_angles(station.position(), earth_fixed.position_km)
            in_maintenance = isinstance(station_status(station, utc), InMaintenance)
            if angles.elevation_deg > station.elevation_mask.degrees and not in_maintenance:
                rate = range_rate(station.position(), earth_fixed)
                in_contact.append(
                    _LiveLink(
                        station,
                        angles,
                        rate,
                        doppler_shift(self._transmitter.frequency_mhz, rate),
                        link_budget(angles.range_km, self._transmitter, station.receiver()),
                    )
                )
                self._start_pass(station)
            else:
                self._end_pass(station, utc)
        self._position_at = utc
        self._in_contact = in_contact
        # max keeps the first of equal margins, so ties go to catalogue order.
        self._prime = max(in_contact, key=lambda seen: seen.budget.link_margin_db, default=None)

    def _start_pass(self, station: GroundStation) -> None:
        if station.id not in self._passes:
            self._passes[station.id] = _PassCounts()
            self._last_passes.pop(station.id, None)

    def _end_pass(self, station: GroundStation, utc: datetime) -> None:
        counts = self._passes.pop(station.id, None)
        if counts is not None:
            self._last_passes[station.id] = LastPass(
                station, utc, counts.frames_received, counts.frames_lost
            )

    def _fresh(self, now: datetime) -> bool:
        return self._position_at is not None and now - self._position_at <= POSITION_GOOD_FOR

    def links(self, now: datetime) -> list[StationLink]:
        """Return the stations in contact, in catalogue order; none when the position is old."""
        if not self._fresh(now):
            return []
        return [
            StationLink(
                station=seen.station,
                look_angles=seen.look_angles,
                range_rate_km_per_s=seen.range_rate_km_per_s,
                doppler_shift_hz=seen.doppler_shift_hz,
                budget=seen.budget,
                frames_received=self._passes[seen.station.id].frames_received,
                frames_lost=self._passes[seen.station.id].frames_lost,
            )
            for seen in self._in_contact
        ]

    def prime(self, now: datetime) -> GroundStation | None:
        """Return the Prime station: the best Link margin in contact, ties to catalogue order."""
        if not self._fresh(now) or self._prime is None:
            return None
        return self._prime.station

    def last_passes(self) -> list[LastPass]:
        """Return the last Pass totals of the stations between Passes, in catalogue order."""
        return [
            self._last_passes[station.id]
            for station in self._stations
            if station.id in self._last_passes
        ]

    def receive(self, frame: bytes, now: datetime) -> bool:
        """Take a Frame from the spacecraft; return whether the Prime station decoded it."""
        prime = self._prime
        if not self._fresh(now) or prime is None:
            return False
        prime_decoded = False
        for seen in self._in_contact:
            decoded = self._draws.random() >= seen.budget.frame_loss_probability
            counts = self._passes[seen.station.id]
            if decoded:
                counts.frames_received += 1
            else:
                counts.frames_lost += 1
            if seen is prime:
                prime_decoded = decoded
        if not prime_decoded:
            return False
        self._forward(frame)
        self._last_forwarded = ForwardedFrame(utc=now, station=prime.station)
        return True

    @property
    def last_forwarded(self) -> ForwardedFrame | None:
        """The last Frame forwarded, or None since the emulator started."""
        return self._last_forwarded
