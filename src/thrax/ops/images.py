"""The Image catalogue (D28): every Image the spacecraft reports, kept by mission."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.ops.logbook import LIVE
from thrax.ops.yamcs_client import ArchivedPacket, ReceivedValue, YamcsSource

CAPTURE_REPORT = "/BALKAN2/capture_report"
FILE_LIST = "/BALKAN2/file_list"

GPS_EPOCH = datetime(1980, 1, 6, tzinfo=UTC)
GPS_MINUS_UTC_S = 18
"""Leap seconds between GPS time and UTC, unchanged since 2017: the file list's times are GPS."""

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


def listed_image(entry: dict) -> Image:
    """An Image a file list shows, with no footprint or attitude: a file list carries neither."""
    number = int(str(entry["number"]))
    bands = str(entry["bands"])
    if bands not in ("PAN", "ALL"):
        raise ValueError(f"{bands} isn't PAN or ALL")
    return Image(
        number=number,
        file_name=file_name(number, bands),
        captured_at=GPS_EPOCH + timedelta(seconds=int(str(entry["taken_at"])) - GPS_MINUS_UTC_S),
        size_bytes=int(str(entry["size"])),
        bands=bands,
        latitude_deg=None,
        longitude_deg=None,
        slant_range_km=None,
        heading_deg=None,
        body_rate_deg_s=None,
        pointing_error_deg=None,
        adcs_mode=None,
        state="onboard",
        deleted_at=None,
    )


class FileList(BaseModel):
    """One whole answer to PAYLOAD_LIST: every part came down."""

    made_at: datetime
    """When the Onboard Software made it, by the onboard clock."""
    images: list[Image]


def file_lists(
    parts: list[tuple[ArchivedPacket, dict[str, object]]],
) -> list[FileList]:
    """The whole file lists among `parts`, oldest first; a list missing a part is left out.

    Every part of one list carries the same time, the moment PAYLOAD_LIST ran.
    """
    by_time: dict[datetime, list[dict[str, object]]] = {}
    for packet, values in parts:
        by_time.setdefault(packet.generated_at, []).append(values)
    whole = []
    for made_at, values in sorted(by_time.items()):
        numbers = {int(str(each["FILE_LIST_PART"])) for each in values}
        expected = int(str(values[0]["FILE_LIST_PARTS"]))
        if numbers != set(range(1, expected + 1)):
            continue
        entries = []
        for each in sorted(values, key=lambda each: int(str(each["FILE_LIST_PART"]))):
            # An empty part has no array at all.
            listed = each.get("FILE_LIST_ENTRIES")
            if isinstance(listed, list):
                entries += [entry for entry in listed if isinstance(entry, dict)]
        whole.append(FileList(made_at=made_at, images=[listed_image(e) for e in entries]))
    return whole


class PayloadStore(BaseModel):
    """The Payload Store as the newest live Housekeeping gives it; None before any has come."""

    used_mb: int | None
    fill_pct: float | None
    files: int | None
    received_at: datetime | None
    """When that Housekeeping reached the ground."""
    file_list_at: datetime | None
    """When the newest whole file list was made onboard."""


def payload_store(yamcs: YamcsSource, file_list_at: datetime | None) -> PayloadStore:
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
        file_list_at=file_list_at,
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

    def mark_deleted(self, number: int, at: datetime) -> None:
        """Mark Image `number` deleted at `at`, if the catalogue has it onboard."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE image SET state = 'deleted', deleted_at = %s "
                "WHERE mission = %s AND number = %s AND state = 'onboard'",
                (at, self.mission, number),
            )

    def check_against(self, listed: FileList) -> None:
        """Add what `listed` shows that the catalogue lacks, and mark gone what it lacks.

        Only Images captured before the list was made can be missing from it.
        """
        for image in listed.images:
            self.add(image)
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE image SET state = 'deleted', deleted_at = %s "
                "WHERE mission = %s AND state = 'onboard' AND captured_at < %s "
                "AND NOT (number = ANY(%s))",
                (
                    listed.made_at,
                    self.mission,
                    listed.made_at,
                    [image.number for image in listed.images],
                ),
            )

        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO file_list (mission, made_at) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (self.mission, listed.made_at),
            )

    def newest_file_list_at(self) -> datetime | None:
        """When the newest whole file list checked against was made, by the onboard clock."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT max(made_at) FROM file_list WHERE mission = %s", (self.mission,)
            ).fetchone()
        return None if row is None else row[0]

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
    """Keeps the mission's catalogue from its Yamcs archive and its command history.

    Each capture report adds its Image once. Each whole file list adds what it shows and marks
    gone what it lacks, and each completed PAYLOAD_DELETE marks its Image deleted.
    """

    def __init__(self, yamcs: YamcsSource, images: Images, now: Callable[[], datetime]) -> None:
        """Read `yamcs` into `images`; `now` sets how far back each check reads."""
        self._yamcs = yamcs
        self._images = images
        self._now = now
        # Each packet's values, once extracted: the listing repeats them every check.
        self._extracted: dict[tuple[str, datetime, int], dict[str, object]] = {}
        self._lists_checked: set[datetime] = set()

    def _read(self, name: str, start: datetime) -> list[tuple[ArchivedPacket, dict[str, object]]]:
        read = []
        for packet in self._yamcs.packets_since(name, start) or []:
            key = (name, packet.generated_at, packet.sequence_number)
            if key not in self._extracted:
                values = self._yamcs.extract(name, packet)
                if values is None:
                    continue
                self._extracted[key] = values
            read.append((packet, self._extracted[key]))
        return read

    def check(self) -> None:
        """Bring the catalogue up to the last 7 days of reports, file lists and deletions."""
        start = self._now() - LOOK_BACK
        for packet, values in self._read(CAPTURE_REPORT, start):
            self._images.add(reported_image(packet, values))
        for listed in file_lists(self._read(FILE_LIST, start)):
            if listed.made_at not in self._lists_checked:
                self._images.check_against(listed)
                self._lists_checked.add(listed.made_at)
        for command in self._yamcs.commands_since(start) or []:
            if command.name == "PAYLOAD_DELETE" and command.outcome == "COMPLETED":
                self._images.mark_deleted(int(command.arguments[0]), command.sent_at)
