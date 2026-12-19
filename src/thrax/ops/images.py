"""The Image catalogue (D28): every Image the spacecraft reports, kept by mission."""

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from psycopg_pool import ConnectionPool
from pydantic import BaseModel, computed_field

from thrax.astro.frames import GeodeticPosition
from thrax.astro.look_angles import sun_elevation_deg
from thrax.ops.logbook import LIVE
from thrax.ops.scenario_runner import TRANSACTIONS_PER_RUN
from thrax.ops.stations_client import StationsSource
from thrax.ops.yamcs_client import (
    ArchivedPacket,
    CommandRecord,
    FileTransfer,
    ReceivedValue,
    YamcsSource,
)
from thrax.spacecraft_model.figures import load_spacecraft_model

logger = logging.getLogger(__name__)

CAPTURE_REPORT = "/BALKAN2/capture_report"
FILE_LIST = "/BALKAN2/file_list"

GPS_EPOCH = datetime(1980, 1, 6, tzinfo=UTC)
GPS_MINUS_UTC_S = 18
"""Leap seconds between GPS time and UTC, unchanged since 2017: the file list's times are GPS."""

OFF_NADIR_LIMIT_DEG = load_spacecraft_model().imager.off_nadir_limit_deg.value

BLURRED_ABOVE_DEG_S = 0.05
"""Rate error that smears a scene: a Thrax assumption, as no published figure exists."""

OFF_TARGET_ABOVE_DEG = 1.0
"""Pointing error that may leave the place off the scene: a Thrax assumption."""

AIMED_AT_THE_GROUND = ("NADIR", "TARGET")
"""The ADCS modes that point the imager, -Z, at the ground; any other leaves an Image off target."""

TOO_DARK_BELOW_DEG = 10.0
"""The Sun's elevation over the footprint below which a scene is too dark to use."""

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
    state: Literal["onboard", "downlinked", "deleted"]
    """Downlinked once a File Downlink brought it down whole; it may still be onboard too."""
    deleted_at: datetime | None
    downlinked_at: datetime | None = None
    bucket_object: str | None = None
    """Where the received file is kept: `bucket/IMG-000042-PAN`."""
    off_nadir_deg: float | None = None
    """The angle between -Z and straight down; none from a file list or an older report."""
    rate_error_deg_s: float | None = None
    """The body rate less the rate its ADCS mode commands; none from a file list or older report."""
    cloud_cover_pct: float | None = None
    """The real cloud cover over the footprint at its hour; none until Open-Meteo has said."""

    @computed_field
    @property
    def beyond_off_nadir_limit(self) -> bool:
        """Taken further off nadir than Imaging Opportunities go: allowed, but too oblique.

        An Image of no ground is far past the limit, but off target already says so.
        """
        return (
            self.latitude_deg is not None
            and self.off_nadir_deg is not None
            and self.off_nadir_deg > OFF_NADIR_LIMIT_DEG
        )

    @computed_field
    @property
    def blurred(self) -> bool:
        """Taken while the body turned against its ADCS mode, so the scene smeared."""
        return self.rate_error_deg_s is not None and self.rate_error_deg_s > BLURRED_ABOVE_DEG_S

    @computed_field
    @property
    def off_target(self) -> bool:
        """Not aimed at its ground: too far off, in a mode that doesn't aim, or at no ground.

        An Image known only from a file list was never reported, so it isn't judged.
        """
        if self.adcs_mode is None:
            return False
        return (
            self.latitude_deg is None
            or self.adcs_mode not in AIMED_AT_THE_GROUND
            or (self.pointing_error_deg or 0.0) > OFF_TARGET_ABOVE_DEG
        )

    @computed_field
    @property
    def too_dark(self) -> bool:
        """Taken with the Sun too low over its footprint; an Image of no ground is off target."""
        if self.latitude_deg is None or self.longitude_deg is None:
            return False
        footprint = GeodeticPosition(
            latitude_deg=self.latitude_deg, longitude_deg=self.longitude_deg, altitude_km=0.0
        )
        return sun_elevation_deg(footprint, self.captured_at) < TOO_DARK_BELOW_DEG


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
        off_nadir_deg=(
            float(str(values["IMAGE_OFF_NADIR"])) if "IMAGE_OFF_NADIR" in values else None
        ),
        rate_error_deg_s=(
            float(str(values["IMAGE_RATE_ERR"])) if "IMAGE_RATE_ERR" in values else None
        ),
        state="onboard",
        deleted_at=None,
    )


_COLUMNS = (
    "number, file_name, captured_at, size_bytes, bands, latitude_deg, longitude_deg,"
    " slant_range_km, heading_deg, body_rate_deg_s, pointing_error_deg, adcs_mode, state,"
    " deleted_at, downlinked_at, bucket_object, off_nadir_deg, rate_error_deg_s, cloud_cover_pct"
)

_REPORTED_ONLY = (
    "latitude_deg",
    "longitude_deg",
    "slant_range_km",
    "heading_deg",
    "body_rate_deg_s",
    "pointing_error_deg",
    "adcs_mode",
    "off_nadir_deg",
    "rate_error_deg_s",
)
"""What only a capture report says of an Image; every report gives its ADCS mode."""


_IMAGE_NAME = re.compile(r"^IMG-(\d{6})-(PAN|ALL)$")


def image_number(name: str) -> int | None:
    """The number in an Image's file name, IMG-000042-PAN; None for any other name."""
    found = _IMAGE_NAME.match(name)
    return None if found is None else int(found.group(1))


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


type DownlinkState = Literal["queued", "sending", "paused", "completed", "failed"]

_DOWNLINK_STATES: dict[str, DownlinkState] = {
    "QUEUED": "queued",
    "RUNNING": "sending",
    "PAUSED": "paused",
    "COMPLETED": "completed",
    "CANCELLING": "failed",
    "FAILED": "failed",
}


class FileDownlink(BaseModel):
    """One File Downlink as S15 shows it."""

    id: str
    file_name: str
    number: int | None
    """The Image's number; None for a file that isn't an Image's."""
    state: DownlinkState
    bytes_received: int
    bytes_total: int
    started_at: datetime


def of_mission(transfers: list[FileTransfer], mission: str) -> list[FileTransfer]:
    """The transfers of `mission`: a Live Mission's all, a run's those in its own block."""
    if mission.startswith(LIVE):
        return transfers
    first = int(mission) * TRANSACTIONS_PER_RUN
    return [each for each in transfers if first <= each.transaction < first + TRANSACTIONS_PER_RUN]


def file_downlinks(
    transfers: list[FileTransfer],
    commands: list[CommandRecord],
    images: list[Image],
) -> list[FileDownlink]:
    """The transfers as S15 shows them, newest first, after the ones still waiting onboard.

    A waiting one is an FS_DOWNLINK the spacecraft took whose Image has no transfer yet: the
    ground knows of a transfer only once its Metadata arrives.
    """
    started = {image_number(each.object_name) for each in transfers}
    sizes = {image.number: image for image in images}
    waiting = [
        FileDownlink(
            id=f"waiting-{command.id}",
            file_name=sizes[number].file_name,
            number=number,
            state="queued",
            bytes_received=0,
            bytes_total=sizes[number].size_bytes,
            started_at=command.sent_at,
        )
        for command in commands
        if command.name == "FS_DOWNLINK"
        and command.outcome == "COMPLETED"
        and (number := int(command.arguments[0])) not in started
        and number in sizes
        and sizes[number].state == "onboard"
    ]
    return waiting + [
        FileDownlink(
            id=transfer.id,
            file_name=transfer.object_name,
            number=image_number(transfer.object_name),
            state=_DOWNLINK_STATES[transfer.state],
            bytes_received=transfer.size_transferred,
            bytes_total=transfer.total_size,
            started_at=transfer.created_at,
        )
        for transfer in sorted(transfers, key=lambda each: each.created_at, reverse=True)
    ]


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
        """Add `image`; one already there only gains what a file list couldn't say of it.

        A capture report can come down after the file list that first showed its Image.
        """
        with self._pool.connection() as connection:
            connection.execute(
                f"INSERT INTO image (mission, {_COLUMNS}) "
                f"VALUES (%s, {', '.join(['%s'] * len(Image.model_fields))}) "
                "ON CONFLICT (mission, number) DO UPDATE SET "
                f"{', '.join(f'{column} = EXCLUDED.{column}' for column in _REPORTED_ONLY)} "
                "WHERE image.adcs_mode IS NULL AND EXCLUDED.adcs_mode IS NOT NULL",
                (
                    self.mission,
                    *image.model_dump(exclude=set(Image.model_computed_fields)).values(),
                ),
            )

    def mark_deleted(self, number: int, at: datetime) -> None:
        """Mark Image `number` deleted at `at`, unless it is already."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE image SET state = 'deleted', deleted_at = %s "
                "WHERE mission = %s AND number = %s AND state <> 'deleted'",
                (at, self.mission, number),
            )

    def mark_downlinked(self, number: int, at: datetime, bucket_object: str) -> None:
        """Mark Image `number` downlinked at `at`, kept as `bucket_object`, once.

        One already known to be deleted onboard stays deleted, but it did come down.
        """
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE image SET downlinked_at = %s, bucket_object = %s, "
                "state = CASE state WHEN 'onboard' THEN 'downlinked' ELSE state END "
                "WHERE mission = %s AND number = %s AND downlinked_at IS NULL",
                (at, bucket_object, self.mission, number),
            )

    def set_cloud_cover(self, number: int, cover_pct: float) -> None:
        """Keep Image `number`'s cloud cover; the weather it saw doesn't change, so once."""
        with self._pool.connection() as connection:
            connection.execute(
                "UPDATE image SET cloud_cover_pct = %s "
                "WHERE mission = %s AND number = %s AND cloud_cover_pct IS NULL",
                (cover_pct, self.mission, number),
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
                "WHERE mission = %s AND state <> 'deleted' AND captured_at < %s "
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

    Each capture report adds its Image once, or fills in one a file list showed first. Each whole
    file list adds what it shows and marks gone what it lacks, and each completed PAYLOAD_DELETE
    marks its Image deleted.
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
        for transfer in of_mission(self._yamcs.file_transfers(start) or [], self._images.mission):
            number = image_number(transfer.object_name)
            if transfer.state == "COMPLETED" and number is not None:
                self._images.mark_downlinked(
                    number, self._now(), f"{transfer.bucket}/{transfer.object_name}"
                )
        for command in self._yamcs.commands_since(start) or []:
            if command.name == "PAYLOAD_DELETE" and command.outcome == "COMPLETED":
                self._images.mark_deleted(int(command.arguments[0]), command.sent_at)


class DownlinkResumer:
    """Resumes each paused File Downlink while an S-band station has BALKAN-2-SIM in contact.

    Yamcs pauses a transfer once its PDUs stop, as at LOS, and only the ground can resume one.
    Resuming whenever an S-band station is in contact also brings back one that stalled mid-Pass.
    """

    def __init__(
        self,
        yamcs: YamcsSource,
        stations: StationsSource,
        now: Callable[[], datetime],
        mission: str = LIVE,
    ) -> None:
        """Resume `mission`'s transfers while `stations` has an S-band station in contact."""
        self._yamcs = yamcs
        self._stations = stations
        self._now = now
        self._mission = mission

    def check(self) -> None:
        """Resume the paused transfers, if an S-band station is in contact now."""
        links = self._stations.in_contact() or []
        if not any(link.sband is not None for link in links):
            return
        transfers = self._yamcs.file_transfers(self._now() - LOOK_BACK) or []
        for transfer in of_mission(transfers, self._mission):
            if transfer.state == "PAUSED":
                logger.info("Resuming File Downlink %s at an S-band station", transfer.id)
                self._yamcs.resume_transfer(transfer.id)
