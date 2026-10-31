"""The Image catalogue (D28): every Image the spacecraft reports, kept by mission."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Literal

from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.ops.logbook import LIVE
from thrax.ops.yamcs_client import ArchivedPacket, ReceivedValue, YamcsSource

CAPTURE_REPORT = "/BALKAN2/capture_report"

LOOK_BACK = timedelta(days=7)
"""How far back each check reads: a capture's report comes down within a day or two of it."""

type Bands = Literal["PAN", "ALL"]


class Image(BaseModel):
    """One Image as Thrax knows it: from its capture report, and where it is now."""

    number: int
    file_name: str
    captured_at: datetime
    size_bytes: int
    bands: Bands
    latitude_deg: float | None
    """The footprint centre; none when -Z missed the Earth."""
    longitude_deg: float | None
    slant_range_km: float | None
    heading_deg: float | None
    body_rate_deg_s: float | None
    pointing_error_deg: float | None
    adcs_mode: str | None
    state: Literal["onboard", "deleted"]
    deleted_at: datetime | None


def file_name(number: int, bands: Bands) -> str:
    """The Image's name, as the Onboard Software makes it: IMG-000042-PAN."""
    return f"IMG-{number:06d}-{bands}"


def reported_image(packet: ArchivedPacket, values: dict[str, object]) -> Image:
    """The Image a capture report tells of; raises KeyError or ValueError for a malformed one."""
    number = int(str(values["IMAGE_NUMBER"]))
    bands = str(values["IMAGE_BANDS"])
    if bands not in ("PAN", "ALL"):
        raise ValueError(f"{bands} isn't PAN or ALL")
    on_earth = values["IMAGE_ON_EARTH"] == "ON_EARTH"

    def figure(name: str) -> float | None:
        return float(str(values[name])) if on_earth else None

    return Image(
        number=number,
        file_name=file_name(number, bands),
        captured_at=packet.generated_at,
        size_bytes=int(str(values["IMAGE_SIZE"])),
        bands=bands,
        latitude_deg=figure("IMAGE_LAT"),
        longitude_deg=figure("IMAGE_LON"),
        slant_range_km=figure("IMAGE_RANGE"),
        heading_deg=figure("IMAGE_HEADING"),
        body_rate_deg_s=float(str(values["IMAGE_RATE"])),
        pointing_error_deg=float(str(values["IMAGE_POINT_ERR"])),
        adcs_mode=str(values["IMAGE_ADCS_MODE"]),
        state="onboard",
        deleted_at=None,
    )


_COLUMNS = (
    "number, file_name, captured_at, size_bytes, bands, latitude_deg, longitude_deg,"
    " slant_range_km, heading_deg, body_rate_deg_s, pointing_error_deg, adcs_mode, state,"
    " deleted_at"
)


class PayloadStore(BaseModel):
    """The Payload Store as the newest live Housekeeping gives it; None before any has come."""

    used_mb: int | None
    fill_pct: float | None
    files: int | None
    received_at: datetime | None
    """When that Housekeeping reached the ground."""


def payload_store(yamcs: YamcsSource) -> PayloadStore:
    """Read the Payload Store's figures from `yamcs`'s newest live Housekeeping."""
    used = yamcs.received_value("PAYLOAD_USED_MB")
    fill = yamcs.received_value("PAYLOAD_FILL_PCT")
    files = yamcs.received_value("PAYLOAD_FILES")

    def number(value: ReceivedValue | None) -> float | None:
        return value.value if value is not None and not isinstance(value.value, str) else None

    used_mb, fill_pct, file_count = number(used), number(fill), number(files)
    return PayloadStore(
        used_mb=None if used_mb is None else int(used_mb),
        fill_pct=fill_pct,
        files=None if file_count is None else int(file_count),
        received_at=None if used is None else used.received_at,
    )


class Images:
    """One mission's Image catalogue in PostgreSQL."""

    def __init__(self, pool: ConnectionPool, mission: str = LIVE) -> None:
        """Keep `mission`'s Images in the database behind `pool`."""
        self._pool = pool
        self.mission = mission

    def add(self, image: Image) -> None:
        """Add `image`, unless the catalogue has its number already."""
        with self._pool.connection() as connection:
            connection.execute(
                f"INSERT INTO image (mission, {_COLUMNS}) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (mission, number) DO NOTHING",
                (self.mission, *image.model_dump().values()),
            )

    def all(self) -> list[Image]:
        """Return every Image, newest first."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                f"SELECT {_COLUMNS} FROM image WHERE mission = %s "
                "ORDER BY captured_at DESC, number DESC",
                (self.mission,),
            ).fetchall()
        fields = list(Image.model_fields)
        return [Image(**dict(zip(fields, row, strict=True))) for row in rows]


class ImageWatcher:
    """Adds each Image a capture report tells of, once, from the mission's Yamcs archive."""

    def __init__(self, yamcs: YamcsSource, images: Images, now: Callable[[], datetime]) -> None:
        """Read `yamcs` into `images`; `now` sets how far back each check reads."""
        self._yamcs = yamcs
        self._images = images
        self._now = now
        # The reports already read: each is extracted once, though the listing repeats them.
        self._seen: set[tuple[datetime, int]] = set()

    def check(self) -> None:
        """Add the Image of each capture report of the last 7 days not read before."""
        packets = self._yamcs.packets_since(CAPTURE_REPORT, self._now() - LOOK_BACK) or []
        for packet in packets:
            key = (packet.generated_at, packet.sequence_number)
            if key in self._seen:
                continue
            values = self._yamcs.extract(CAPTURE_REPORT, packet)
            if values is None:
                continue
            self._images.add(reported_image(packet, values))
            self._seen.add(key)
