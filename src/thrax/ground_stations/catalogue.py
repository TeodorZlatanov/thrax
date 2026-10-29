"""The ground station catalogue (D2): where each station is, what it can hear, and the sources."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from thrax.astro.frames import GeodeticPosition
from thrax.astro.link_budget import Receiver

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


class GroundStation(_Strict):
    """One ground station, every value with its Provenance."""

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1)
    location: StationLocation
    altitude: StationAltitude
    elevation_mask: ElevationMask
    bands: Bands
    uhf_receive: UhfReceive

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
    return f"{field}: {problem['msg']}"
