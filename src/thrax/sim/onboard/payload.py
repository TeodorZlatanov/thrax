"""The imager and its Payload Store: the Images `IMG_CAPTURE` takes, and the reports on them."""

import math
import struct
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import IntEnum
from typing import Protocol

from thrax.pointing.law import IMAGER_AXIS, AdcsMode
from thrax.pointing.rotation import Vec3, angle_between, subtract
from thrax.sim.ccsds import gps_seconds

PAYLOAD_SERVICE = 128
"""A Thrax-defined service, the first mission-specific one: PUS-C has no imager service."""
CAPTURE_REPORT = 1
FILE_LIST_REPORT = 2

IMG_CAPTURE_FUNCTION = 6
PAYLOAD_LIST_FUNCTION = 7
PAYLOAD_DELETE_FUNCTION = 8

FILE_LIST_PART_SIZE = 16
"""Images in each file list report: 16 make a 232-octet packet, as many as a Frame holds."""

CAPTURE_S = 3
"""How long a scene takes: the ground track crosses the 19.4 km swath in about 2.75 s at 7 km/s."""

TURNED_WITHIN_RAD = math.radians(1)
"""In NADIR a scene starts once the turn along the track is this near done (Thrax assumption)."""
STEADY_WITHIN_DEG_S = 0.025
"""And once the rate error is below this, half of what blurs an Image: with a degree still to turn
the body closes on it at 0.07 °/s."""
TURN_BEFORE = timedelta(minutes=5)
"""How long before a time-tagged IMG_CAPTURE the turn starts; it takes about 2.5 at most."""
WAITS_AT_MOST = timedelta(minutes=5)
"""How long an Image waits for the turn. One that can't finish, as with a wheel seized, must not
keep the imager busy for ever."""
AT_ONCE = timedelta(seconds=2)
"""An Image started within this of its Command didn't have to wait: it is the next tick."""

_CAPTURE_REPORT = struct.Struct(">IBIBffffffBff")
_FILE_LIST_HEAD = struct.Struct(">BBB")
_FILE_LIST_ENTRY = struct.Struct(">IBII")


class Bands(IntEnum):
    """Which bands an Image holds, as `IMG_CAPTURE`'s argument carries it."""

    PAN = 1
    """The panchromatic band alone."""
    ALL = 2
    """Every band, the panchromatic one too."""


class Sight(Protocol):
    """Where the imager's axis, -Z, meets the ground, as the physics reads it."""

    @property
    def latitude_deg(self) -> float:
        """Geodetic latitude."""
        ...

    @property
    def longitude_deg(self) -> float:
        """Longitude, east positive."""
        ...

    @property
    def slant_range_km(self) -> float:
        """From the spacecraft to the point."""
        ...

    @property
    def heading_deg(self) -> float:
        """The ground track's direction there, clockwise from north."""
        ...


@dataclass(frozen=True)
class ImagerFigures:
    """What the Onboard Software knows of the imager, from the spacecraft model file."""

    image_bytes_per_band: int
    bands: int
    store_bytes: int

    def image_bytes(self, bands: Bands) -> int:
        """The size of one Image of `bands`."""
        return self.image_bytes_per_band * (1 if bands is Bands.PAN else self.bands)


@dataclass(frozen=True)
class SeenGround:
    """A `Sight` as the Payload Store keeps it."""

    latitude_deg: float
    longitude_deg: float
    slant_range_km: float
    heading_deg: float

    @classmethod
    def of(cls, sight: Sight) -> SeenGround:
        """Keep `sight`'s figures."""
        return cls(
            latitude_deg=sight.latitude_deg,
            longitude_deg=sight.longitude_deg,
            slant_range_km=sight.slant_range_km,
            heading_deg=sight.heading_deg,
        )


@dataclass(frozen=True)
class ImageRecord:
    """One Image in the Payload Store: what it holds, where it looked, and how it was held.

    Its pixels are never kept: an Image is its record and its size.
    """

    number: int
    """Counted up from 1 and never reused, so each Image keeps one name."""
    taken_at: datetime
    """When the capture started, by the onboard clock."""
    bands: Bands
    size_bytes: int
    sight: SeenGround | None
    """None when -Z missed the Earth."""
    body_rate_deg_s: float
    pointing_error_deg: float
    adcs_mode: AdcsMode
    off_nadir_deg: float = 0.0
    """The angle between -Z and straight down at capture."""
    rate_error_deg_s: float = 0.0
    """How fast the body turned against the rate its ADCS mode commands: the scene's smear."""


@dataclass(frozen=True)
class WaitingImage:
    """An IMG_CAPTURE accepted but not started: in NADIR the spacecraft turns for it first."""

    bands: Bands
    time_tagged: bool
    """Whether the Onboard Schedule ran it, so its report waits for the ground."""
    since: datetime
    """When it was accepted, by the Sim Clock."""


@dataclass(frozen=True)
class CaptureUnderWay:
    """The Image the imager is taking, and what becomes of its capture report."""

    record: ImageRecord
    ends_at: datetime
    send_report: bool
    """Whether the report goes down at once: the ground sent the Command, so may be listening."""
    hold_report: bool
    """Whether it is held for the next Command that shows a station is listening."""


def file_name(number: int, bands: Bands) -> str:
    """The Image's name on every screen and in every Command: IMG-000042-PAN."""
    return f"IMG-{number:06d}-{bands.name}"


def capture_report(record: ImageRecord) -> bytes:
    """The capture report's source data; its packet time is the capture's start.

    The footprint's four figures are zero when -Z missed the Earth, which the flag says.
    """
    sight = record.sight
    return _CAPTURE_REPORT.pack(
        record.number,
        record.bands,
        record.size_bytes,
        sight is not None,
        sight.latitude_deg if sight else 0.0,
        sight.longitude_deg if sight else 0.0,
        sight.slant_range_km if sight else 0.0,
        sight.heading_deg if sight else 0.0,
        record.body_rate_deg_s,
        record.pointing_error_deg,
        record.adcs_mode,
        record.off_nadir_deg,
        record.rate_error_deg_s,
    )


def file_list_reports(store: tuple[ImageRecord, ...]) -> list[bytes]:
    """The file list's source data, one report a part: which part, of how many, and its Images.

    Each Image is its number, `bands`, size and capture time in GPS seconds. An empty Payload
    Store still answers, with one part and no Images.
    """
    parts = [
        store[start : start + FILE_LIST_PART_SIZE]
        for start in range(0, max(len(store), 1), FILE_LIST_PART_SIZE)
    ]
    return [
        _FILE_LIST_HEAD.pack(number, len(parts), len(images))
        + b"".join(
            _FILE_LIST_ENTRY.pack(
                image.number, image.bands, image.size_bytes, gps_seconds(image.taken_at)
            )
            for image in images
        )
        for number, images in enumerate(parts, start=1)
    ]


def off_nadir_deg(nadir_direction: Vec3 | None) -> float:
    """The angle between the imager's axis, -Z, and straight down; zero without an orbit."""
    if nadir_direction is None:
        return 0.0
    return math.degrees(angle_between(IMAGER_AXIS, nadir_direction))


def body_rate_deg_s(rate_rad_s: tuple[float, float, float]) -> float:
    """The body rate's size in °/s, as the capture report gives it."""
    return math.degrees(math.sqrt(sum(each**2 for each in rate_rad_s)))


def rate_error_deg_s(rate_rad_s: Vec3, commanded_rad_s: Vec3) -> float:
    """The size in °/s of the body rate less the rate its ADCS mode commands."""
    return body_rate_deg_s(subtract(rate_rad_s, commanded_rad_s))
