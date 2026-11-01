"""The ground station catalogue (D2): where each station is, what it can hear, and the sources.

It also lists each station's planned maintenance windows.
"""

import math
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Self

import yaml
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from thrax.astro.frames import GeodeticPosition
from thrax.astro.link_budget import Receiver, Transmitter

STATION_CATALOGUE_FILE = Path(__file__).with_name("stations.yaml")


class StationCatalogueError(Exception):
    """The station catalogue is missing a value or holds one that can't be right."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Provenance(_Strict):
    """Where a station value was taken from; the URL is absent for Thrax's own defaults."""

    name: str = Field(min_length=1)
    url: str | None = None


class StationLocation(_Strict):
    """The antenna's WGS-84 latitude and longitude, approximate when only a town is published."""

    latitude_deg: float = Field(ge=-90, le=90)
    longitude_deg: float = Field(ge=-180, le=180)
    approximate: bool
    source: Provenance


class StationAltitude(_Strict):
    """The antenna's height above the WGS-84 ellipsoid, in metres."""

    metres: float = Field(ge=-500, le=9000)
    approximate: bool
    source: Provenance


class ElevationMask(_Strict):
    """The lowest elevation at which the station can track the spacecraft, in degrees."""

    degrees: float = Field(ge=0, le=90)
    source: Provenance


class Bands(_Strict):
    """The radio bands the station is published to support; empty when none are published."""

    names: list[str]
    source: Provenance


class AntennaGain(_Strict):
    """The station antenna's gain towards the spacecraft, in dBi for a circularly polarised wave."""

    dbic: float = Field(ge=-10, le=40)
    source: Provenance


class SystemNoiseTemperature(_Strict):
    """The receiving system's noise temperature, sky and receiver together, in kelvin."""

    kelvin: float = Field(ge=10, le=5000)
    source: Provenance


class Loss(_Strict):
    """A loss along the downlink, in dB."""

    db: float = Field(ge=0, le=20)
    source: Provenance


class RequiredEbN0(_Strict):
    """The Eb/N0 the modem needs to decode Frames, in dB, before any implementation loss."""

    db: float = Field(ge=0, le=30)
    source: Provenance


class UhfReceive(_Strict):
    """The figures the link budget needs for the station's UHF receiver."""

    antenna_gain: AntennaGain
    system_noise_temperature: SystemNoiseTemperature
    polarisation_loss: Loss
    atmospheric_and_ionospheric_loss: Loss
    pointing_and_cable_loss: Loss
    required_eb_n0: RequiredEbN0
    implementation_loss: Loss


class TransmitPower(_Strict):
    """The power the station's transmitter puts into its antenna, in watts."""

    watts: float = Field(gt=0, le=10_000)
    source: Provenance


class UhfTransmit(_Strict):
    """The figures the uplink link budget needs for a station's UHF transmitter."""

    transmit_power: TransmitPower
    antenna_gain: AntennaGain


class GOverT(_Strict):
    """A receiving system's figure of merit: its gain over its noise temperature, in dB/K."""

    db_per_k: float = Field(ge=-40, le=60)
    source: Provenance


class SbandReceive(_Strict):
    """The station's S-band receiver; the link's losses are the spacecraft model's, shared."""

    g_over_t: GOverT


def _in_utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC)


UtcTime = Annotated[AwareDatetime, AfterValidator(_in_utc)]
"""A time with its offset written out, held in UTC."""


class MaintenanceWindow(_Strict):
    """A planned outage: the station hears nothing from `start` (included) to `end` (excluded)."""

    start: UtcTime
    end: UtcTime
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

    @model_validator(mode="after")
    def _ends_after_it_starts(self) -> Self:
        if self.end <= self.start:
            raise ValueError(f"end {self.end:%Y-%m-%dT%H:%M:%SZ} isn't after the start")
        return self


class GroundStation(_Strict):
    """One ground station, every value with its Provenance, and its maintenance windows."""

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1)
    location: StationLocation
    altitude: StationAltitude
    elevation_mask: ElevationMask
    bands: Bands
    uhf_receive: UhfReceive
    uhf_transmit: UhfTransmit | None
    """None for a receive-only station."""
    sband_receive: SbandReceive | None
    """None for a station that can't receive S-band."""
    maintenance_windows: list[MaintenanceWindow]

    @model_validator(mode="after")
    def _windows_do_not_overlap(self) -> Self:
        in_order = sorted(self.maintenance_windows, key=lambda window: window.start)
        for earlier, later in pairwise(in_order):
            if later.start < earlier.end:
                raise ValueError(
                    f"maintenance_windows: the window from {earlier.start:%Y-%m-%dT%H:%M:%SZ} "
                    f"overlaps the one from {later.start:%Y-%m-%dT%H:%M:%SZ}"
                )
        return self

    @property
    def can_transmit(self) -> bool:
        """Whether the station can send Commands up: only a station with a transmitter can."""
        return self.uhf_transmit is not None

    @property
    def has_sband(self) -> bool:
        """Whether the station can receive S-band, so an Image can come down in its Passes."""
        return self.sband_receive is not None

    def position(self) -> GeodeticPosition:
        """Return the antenna's position in the form the `astro` maths takes."""
        return GeodeticPosition(
            latitude_deg=self.location.latitude_deg,
            longitude_deg=self.location.longitude_deg,
            altitude_km=self.altitude.metres / 1000,
        )

    def receiver(self) -> Receiver:
        """Return the UHF receive figures in the form the `astro` link budget takes."""
        receive = self.uhf_receive
        return Receiver(
            antenna_gain_dbic=receive.antenna_gain.dbic,
            system_noise_temperature_k=receive.system_noise_temperature.kelvin,
            losses_db=receive.polarisation_loss.db
            + receive.atmospheric_and_ionospheric_loss.db
            + receive.pointing_and_cable_loss.db,
            required_eb_n0_db=receive.required_eb_n0.db,
            implementation_loss_db=receive.implementation_loss.db,
        )

    def uplink_transmitter(self, *, frequency_mhz: float, data_rate_bps: float) -> Transmitter:
        """Return the station's UHF transmitter for the uplink budget.

        Raises ValueError for a receive-only station.
        """
        if self.uhf_transmit is None:
            raise ValueError(f"{self.name} is receive only")
        return Transmitter(
            frequency_mhz=frequency_mhz,
            power_dbm=10 * math.log10(self.uhf_transmit.transmit_power.watts * 1000),
            antenna_gain_dbi=self.uhf_transmit.antenna_gain.dbic,
            data_rate_bps=data_rate_bps,
        )

    def uplink_receiver(
        self, *, antenna_gain_dbi: float, system_noise_temperature_k: float
    ) -> Receiver:
        """Return the spacecraft's receiver as this station's uplink reaches it.

        The path's losses are the same either way, and the spacecraft's modem needs the same Eb/N0
        as the station's (Thrax assumption), so both come from the station's receive figures.
        """
        downlink = self.receiver()
        return Receiver(
            antenna_gain_dbic=antenna_gain_dbi,
            system_noise_temperature_k=system_noise_temperature_k,
            losses_db=downlink.losses_db,
            required_eb_n0_db=downlink.required_eb_n0_db,
            implementation_loss_db=downlink.implementation_loss_db,
        )


def load_station_catalogue(path: Path = STATION_CATALOGUE_FILE) -> list[GroundStation]:
    """Read and check the catalogue; raises StationCatalogueError naming the station and field."""
    try:
        entries = yaml.safe_load(path.read_text())["stations"]
    except (OSError, yaml.YAMLError, KeyError, TypeError) as error:
        raise StationCatalogueError(f"{path}: can't read a list of stations ({error})") from error
    stations = []
    for index, entry in enumerate(entries):
        try:
            stations.append(GroundStation.model_validate(entry))
        except ValidationError as error:
            raise StationCatalogueError(
                f"{path}: station {_label(entry, index)}: {_first_problem(error)}"
            ) from error
    return stations


def _label(entry: object, index: int) -> str:
    if isinstance(entry, dict):
        return str(entry.get("name") or entry.get("id") or f"#{index + 1}")
    return f"#{index + 1}"


def _first_problem(error: ValidationError) -> str:
    problem = error.errors()[0]
    field = ".".join(str(part) for part in problem["loc"])
    return f"{field}: {problem['msg']}" if field else problem["msg"]
