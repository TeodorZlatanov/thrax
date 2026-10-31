"""Which stations hear BALKAN-2-SIM, how good each link is, and which Frames get through either way.

Down, a station passes the Frames it decodes to Yamcs. Up, the uplink station sends Yamcs's TC
Frames to the spacecraft.
"""

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.frames import teme_state_to_earth_fixed
from thrax.astro.link_budget import (
    LinkBudget,
    Receiver,
    Transmitter,
    frame_loss_probability,
    link_budget,
)
from thrax.astro.look_angles import LookAngles, look_angles
from thrax.astro.propagation import TemeState
from thrax.astro.range_rate import doppler_shift, range_rate
from thrax.ground_stations.catalogue import GroundStation
from thrax.ground_stations.status import InMaintenance, station_status
from thrax.stations.outages import Outages
from thrax.stations.pass_log import LoggedPass

POSITION_GOOD_FOR = timedelta(seconds=3)
"""How long a position stays usable; after that, with no newer one, nothing is forwarded."""


@dataclass(frozen=True)
class UplinkRadio:
    """What every uplink budget shares: its frequency and rate, and BALKAN-2-SIM's receiver."""

    frequency_mhz: float
    data_rate_bps: float
    spacecraft_antenna_gain_dbi: float
    spacecraft_noise_temperature_k: float


@dataclass(frozen=True)
class Uplink:
    """A station that can transmit, in contact: its uplink budget and the Command Frames it sent."""

    budget: LinkBudget
    command_frames_sent: int


@dataclass(frozen=True)
class StationLink:
    """A station in contact: where the spacecraft is in its sky, its links, and its Frames."""

    station: GroundStation
    aos: datetime
    """The first position of this Pass above the station's mask."""
    look_angles: LookAngles
    range_rate_km_per_s: float
    doppler_shift_hz: float
    budget: LinkBudget
    frames_received: int
    frames_lost: int
    uplink: Uplink | None
    """None for a receive-only station."""


@dataclass(frozen=True)
class LastPass:
    """A station's last Pass, kept from its LOS until its next AOS."""

    station: GroundStation
    los: datetime
    frames_received: int
    frames_lost: int
    command_frames_sent: int


@dataclass(frozen=True)
class ForwardedFrame:
    """When the last Frame was forwarded, and through which Prime station."""

    utc: datetime
    station: GroundStation


@dataclass
class _PassCounts:
    aos: datetime
    best_link_margin_db: float
    best_uplink_margin_db: float | None
    frames_received: int = 0
    frames_lost: int = 0
    command_frames_sent: int = 0


@dataclass(frozen=True)
class _LiveLink:
    station: GroundStation
    look_angles: LookAngles
    range_rate_km_per_s: float
    doppler_shift_hz: float
    budget: LinkBudget
    uplink: LinkBudget | None


@dataclass(frozen=True)
class _UplinkFigures:
    transmitter: Transmitter
    receiver: Receiver


class GroundStationEmulator:
    """Decides, Frame by Frame, which stations decoded it and whether it reaches mission control.

    A station is in contact while the spacecraft is above its elevation mask at a position no
    older than `POSITION_GOOD_FOR`, unless it is in maintenance at that position's time. Each
    station in contact loses a Frame with the probability its Link margin gives. Only the Prime
    station's decoded Frames are forwarded.

    Up, the uplink station is the station that can transmit, in contact, with the best uplink Link
    margin. It sends each Command Frame, and the spacecraft loses it with the probability that
    margin gives. With no uplink station, every Command Frame is dropped.
    """

    def __init__(
        self,
        stations: Sequence[GroundStation],
        transmitter: Transmitter,
        forward: Callable[[bytes], object],
        draws: random.Random,
        *,
        uplink_radio: UplinkRadio,
        send_up: Callable[[bytes], object],
        log_pass: Callable[[LoggedPass], object],
    ) -> None:
        """Watch `stations` for `transmitter`, and pass the Prime station's Frames to `forward`.

        Command Frames that reach the spacecraft go to `send_up`. Each Pass goes to `log_pass` at
        its LOS. `draws` decides each Frame's fate, either way; production seeds it from the
        system, tests fake it.
        """
        self._stations = stations
        self._transmitter = transmitter
        self._forward = forward
        self._draws = draws
        self._send_up = send_up
        self._log_pass = log_pass
        self._uplink_figures = {
            station.id: _UplinkFigures(
                station.uplink_transmitter(
                    frequency_mhz=uplink_radio.frequency_mhz,
                    data_rate_bps=uplink_radio.data_rate_bps,
                ),
                station.uplink_receiver(
                    antenna_gain_dbi=uplink_radio.spacecraft_antenna_gain_dbi,
                    system_noise_temperature_k=uplink_radio.spacecraft_noise_temperature_k,
                ),
            )
            for station in stations
            if station.can_transmit
        }
        self.reset()

    def reset(self) -> None:
        """Forget every link, Pass, count and outage, as at a Scenario run's start; log nothing."""
        self.outages = Outages()
        """A Scenario run's outages; the Live emulator never has one."""
        self._uplink_station: _LiveLink | None = None
        self._command_frames_dropped = 0
        self._position_at: datetime | None = None
        self._last_position_at: datetime | None = None
        """Unlike `_position_at`, kept when a reading has no position: a cut Pass ends here."""
        self._in_contact: list[_LiveLink] = []
        self._prime: _LiveLink | None = None
        self._passes: dict[str, _PassCounts] = {}
        self._last_passes: dict[str, LastPass] = {}
        self._last_forwarded: ForwardedFrame | None = None

    def update_position(self, utc: datetime, teme: TemeState | None) -> None:
        """Take the spacecraft's true position and velocity at `utc`; None when there is none.

        A station's Pass starts at the first position above its mask and ends at the first one
        below it, or the first in a maintenance window. With no position, nothing is in contact
        but no Pass ends. The best Link margins of a Pass are the highest at any of its positions.
        """
        if teme is None:
            self._position_at, self._in_contact = None, []
            self._prime, self._uplink_station = None, None
            return
        earth_fixed = teme_state_to_earth_fixed(teme, utc)
        in_contact = []
        for station in self._stations:
            angles = look_angles(station.position(), earth_fixed.position_km)
            unusable = (
                isinstance(station_status(station, utc), InMaintenance)
                or self.outages.offline_until(station.id, utc) is not None
            )
            if angles.elevation_deg > station.elevation_mask.degrees and not unusable:
                rate = range_rate(station.position(), earth_fixed)
                uplink = self._uplink_figures.get(station.id)
                in_contact.append(
                    _LiveLink(
                        station,
                        angles,
                        rate,
                        doppler_shift(self._transmitter.frequency_mhz, rate),
                        link_budget(angles.range_km, self._transmitter, station.receiver()),
                        link_budget(angles.range_km, uplink.transmitter, uplink.receiver)
                        if uplink
                        else None,
                    )
                )
                self._start_pass(in_contact[-1], utc)
            else:
                self._end_pass(station, utc)
        self._position_at = self._last_position_at = utc
        self._in_contact = in_contact
        # max keeps the first of equal margins, so ties go to catalogue order.
        self._prime = max(in_contact, key=lambda seen: seen.budget.link_margin_db, default=None)
        self._uplink_station = max(
            (seen for seen in in_contact if seen.uplink is not None),
            key=lambda seen: seen.uplink.link_margin_db if seen.uplink else 0,
            default=None,
        )

    def _start_pass(self, seen: _LiveLink, utc: datetime) -> None:
        """Start a Pass at its first position, or raise its best margins at a later one."""
        uplink_margin = seen.uplink.link_margin_db if seen.uplink else None
        counts = self._passes.get(seen.station.id)
        if counts is None:
            self._passes[seen.station.id] = _PassCounts(
                utc, seen.budget.link_margin_db, uplink_margin
            )
            self._last_passes.pop(seen.station.id, None)
            return
        counts.best_link_margin_db = max(counts.best_link_margin_db, seen.budget.link_margin_db)
        if uplink_margin is not None and counts.best_uplink_margin_db is not None:
            counts.best_uplink_margin_db = max(counts.best_uplink_margin_db, uplink_margin)

    def _end_pass(self, station: GroundStation, utc: datetime, *, cut: bool = False) -> None:
        counts = self._passes.pop(station.id, None)
        if counts is None:
            return
        self._last_passes[station.id] = LastPass(
            station,
            utc,
            counts.frames_received,
            counts.frames_lost,
            counts.command_frames_sent,
        )
        self._log_pass(
            LoggedPass(
                station_id=station.id,
                station_name=station.name,
                aos=counts.aos,
                los=utc,
                frames_received=counts.frames_received,
                frames_lost=counts.frames_lost,
                command_frames_sent=counts.command_frames_sent,
                best_link_margin_db=counts.best_link_margin_db,
                best_uplink_margin_db=counts.best_uplink_margin_db,
                cut=cut,
            )
        )

    def cut_every_pass(self) -> None:
        """End each Pass in progress at the last position, logged as cut, as the emulator stops."""
        if self._last_position_at is None:
            return
        for station in self._stations:
            self._end_pass(station, self._last_position_at, cut=True)

    def _fresh(self, now: datetime) -> bool:
        return self._position_at is not None and now - self._position_at <= POSITION_GOOD_FOR

    def links(self, now: datetime) -> list[StationLink]:
        """Return the stations in contact, in catalogue order; none when the position is old."""
        if not self._fresh(now):
            return []
        return [
            StationLink(
                station=seen.station,
                aos=self._passes[seen.station.id].aos,
                look_angles=seen.look_angles,
                range_rate_km_per_s=seen.range_rate_km_per_s,
                doppler_shift_hz=seen.doppler_shift_hz,
                budget=seen.budget,
                frames_received=self._passes[seen.station.id].frames_received,
                frames_lost=self._passes[seen.station.id].frames_lost,
                uplink=Uplink(seen.uplink, self._passes[seen.station.id].command_frames_sent)
                if seen.uplink
                else None,
            )
            for seen in self._in_contact
        ]

    def prime(self, now: datetime) -> GroundStation | None:
        """Return the Prime station: the best Link margin in contact, ties to catalogue order."""
        if not self._fresh(now) or self._prime is None:
            return None
        return self._prime.station

    def uplink_station(self, now: datetime) -> GroundStation | None:
        """Return the uplink station: the best uplink margin in contact, ties to catalogue order."""
        if not self._fresh(now) or self._uplink_station is None:
            return None
        return self._uplink_station.station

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

    def uplink(self, frame: bytes, now: datetime) -> bool:
        """Take a Command Frame from Yamcs; return whether it reached the spacecraft.

        The uplink station counts it as sent even when the spacecraft loses it: the station can't
        tell. A longer Frame is more likely to be lost.
        """
        sender = self._uplink_station
        if not self._fresh(now) or sender is None or sender.uplink is None:
            self._command_frames_dropped += 1
            return False
        self._passes[sender.station.id].command_frames_sent += 1
        loss = frame_loss_probability(
            sender.uplink.eb_n0_db,
            self._uplink_figures[sender.station.id].receiver.implementation_loss_db,
            frame_octets=len(frame),
        )
        if self._draws.random() < loss:
            return False
        self._send_up(frame)
        return True

    @property
    def command_frames_dropped(self) -> int:
        """Command Frames dropped with no uplink station in contact, since the emulator started."""
        return self._command_frames_dropped

    @property
    def last_forwarded(self) -> ForwardedFrame | None:
        """The last Frame forwarded, or None since the emulator started."""
        return self._last_forwarded
