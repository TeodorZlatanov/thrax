"""Cloud cover (D30): the real cloud cover over each Image's footprint, from Open-Meteo, cached.

Open-Meteo's historical weather API answers for one place and day at a time, every hour of it.
Thrax asks for an hour only once it is over by the wall clock, so the answer is the weather, not
a forecast, and keeps every ended hour it is given. The weather doesn't change, so the cache is
only ever added to and is shared by every mission.
"""

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Protocol

import httpx2
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.ops.images import Images

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://archive-api.open-meteo.com"
HOUR = timedelta(hours=1)

ASK_PER_ROUND = 4
"""Places a round may ask about, so a backlog of Images never sends a burst."""

ASK_AGAIN_AFTER = timedelta(minutes=5)
"""How long a place and day, or Open-Meteo itself after a failure, waits to be asked again."""


@dataclass(frozen=True)
class Place:
    """A footprint centre rounded to 0.1°, about 11 km: all that Thrax tells Open-Meteo."""

    latitude_tenths: int
    longitude_tenths: int

    @classmethod
    def of(cls, latitude_deg: float, longitude_deg: float) -> Place:
        """Round a point to the nearest tenth of a degree each way, a half upwards.

        Python's own round() takes a half to the even tenth, which a hand check wouldn't.
        """
        return cls(math.floor(latitude_deg * 10 + 0.5), math.floor(longitude_deg * 10 + 0.5))

    @property
    def latitude_deg(self) -> float:
        """The rounded latitude, as Open-Meteo is asked it."""
        return self.latitude_tenths / 10

    @property
    def longitude_deg(self) -> float:
        """The rounded longitude, as Open-Meteo is asked it."""
        return self.longitude_tenths / 10


class CloudCoverSource(Protocol):
    """Open-Meteo as the ops service sees it, or a fake in tests."""

    def hourly_cloud_cover(self, place: Place, day: date) -> dict[datetime, float] | None:
        """Return the cloud cover in % of each hour of `day` (UTC) it has; None when not now."""
        ...


class _Hourly(BaseModel):
    time: list[str]
    cloud_cover: list[float | None]


class _Answer(BaseModel):
    hourly: _Hourly


class OpenMeteoClient:
    """Reads Open-Meteo's historical weather API: one GET per place and day, with no key."""

    def __init__(
        self,
        base_url: str = OPEN_METEO_URL,
        *,
        timeout_s: float = 10.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Ask the API at `base_url`; tests hand in a `transport` that answers for it."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._transport = transport

    def hourly_cloud_cover(self, place: Place, day: date) -> dict[datetime, float] | None:
        """Return the cloud cover in % of each hour of `day` (UTC); None when it can't be read.

        An hour the answer gives no value for is left out.
        """
        params = {
            "latitude": f"{place.latitude_deg:.1f}",
            "longitude": f"{place.longitude_deg:.1f}",
            "start_date": day.isoformat(),
            "end_date": day.isoformat(),
            "hourly": "cloud_cover",
            "timezone": "GMT",
        }
        try:
            with httpx2.Client(transport=self._transport, timeout=self._timeout_s) as client:
                response = client.get(f"{self._base_url}/v1/archive", params=params)
                response.raise_for_status()
                hourly = _Answer.model_validate(response.json()).hourly
        except (httpx2.HTTPError, ValueError) as error:
            # A pydantic ValidationError is a ValueError, as is JSON that won't decode.
            logger.warning("Open-Meteo can't give the cloud cover now (%s)", error)
            return None
        if len(hourly.time) != len(hourly.cloud_cover):
            logger.warning("Open-Meteo's hours and cloud cover don't pair up")
            return None
        return {
            datetime.fromisoformat(hour).replace(tzinfo=UTC): cover
            for hour, cover in zip(hourly.time, hourly.cloud_cover, strict=True)
            if cover is not None
        }


class CloudCoverCache:
    """The cloud cover Open-Meteo gave, by rounded place and UTC hour, in PostgreSQL."""

    def __init__(self, pool: ConnectionPool) -> None:
        """Keep the cache in the database behind `pool`."""
        self._pool = pool

    def get(self, place: Place, hour: datetime) -> float | None:
        """Return the cloud cover kept for `place` at `hour`; None when none is kept."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT cover_pct FROM cloud_cover "
                "WHERE latitude_tenths = %s AND longitude_tenths = %s AND hour = %s",
                (place.latitude_tenths, place.longitude_tenths, hour),
            ).fetchone()
        return None if row is None else row[0]

    def add(self, place: Place, hours: dict[datetime, float]) -> None:
        """Keep each hour's cloud cover at `place`; an hour already kept stays as it was."""
        with self._pool.connection() as connection:
            for hour, cover in hours.items():
                connection.execute(
                    "INSERT INTO cloud_cover (latitude_tenths, longitude_tenths, hour, cover_pct) "
                    "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (place.latitude_tenths, place.longitude_tenths, hour, cover),
                )


class CloudCoverWatcher:
    """Fills in the cloud cover of one mission's Images, from the cache or one call each.

    `wall_clock` is the real time, not a Scenario run's: an hour is over only once it is over
    for Open-Meteo too.
    """

    def __init__(
        self,
        images: Images,
        cache: CloudCoverCache,
        source: CloudCoverSource,
        wall_clock: Callable[[], datetime],
    ) -> None:
        """Fill `images` from `cache`, asking `source` for what it lacks."""
        self._images = images
        self._cache = cache
        self._source = source
        self._wall_clock = wall_clock
        self._asked_at: dict[tuple[Place, date], datetime] = {}
        self._quiet_until: datetime | None = None

    def check(self) -> None:
        """Give each Image with a footprint and an ended hour its cloud cover, when known."""
        now = self._wall_clock()
        asked = 0
        for image in self._images.all():
            if (
                image.cloud_cover_pct is not None
                or image.latitude_deg is None
                or image.longitude_deg is None
            ):
                continue
            hour = image.captured_at.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
            if hour + HOUR > now:
                continue
            place = Place.of(image.latitude_deg, image.longitude_deg)
            cover = self._cache.get(place, hour)
            if cover is None and asked < ASK_PER_ROUND and self._may_ask(place, hour.date(), now):
                asked += 1
                cover = self._ask(place, hour, now)
            if cover is not None:
                self._images.set_cloud_cover(image.number, cover)

    def _may_ask(self, place: Place, day: date, now: datetime) -> bool:
        if self._quiet_until is not None and now < self._quiet_until:
            return False
        last = self._asked_at.get((place, day))
        return last is None or now - last >= ASK_AGAIN_AFTER

    def _ask(self, place: Place, hour: datetime, now: datetime) -> float | None:
        self._asked_at[(place, hour.date())] = now
        hours = self._source.hourly_cloud_cover(place, hour.date())
        if hours is None:
            self._quiet_until = now + ASK_AGAIN_AFTER
            return None
        self._cache.add(place, {each: cover for each, cover in hours.items() if each + HOUR <= now})
        return hours.get(hour)
