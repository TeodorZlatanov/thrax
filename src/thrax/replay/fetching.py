"""Fetching a stretch of CatSat's Frames from SatNOGS DB, at the pace SatNOGS allows."""

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from threading import Lock
from typing import Literal, Protocol

from pydantic import BaseModel

from thrax.replay.celestrak import CelesTrakUnavailable
from thrax.replay.locator import locator_position, observer_locator
from thrax.replay.satnogs import CATSAT_NORAD_ID, HeardFrame, SatnogsUnavailable, TelemetryPage
from thrax.replay.stretches import Station, Stretch, StretchStore

logger = logging.getLogger(__name__)

STRETCH_SPAN = timedelta(days=14)
REQUEST_GAP = timedelta(seconds=10)
"""SatNOGS DB allows 6 requests a minute: one every 10 s at most, token or not."""


class TelemetrySource(Protocol):
    """SatNOGS DB as the fetch sees it."""

    def first_page(self, norad_id: int, start: datetime, end: datetime) -> TelemetryPage:
        """Return the first page of the satellite's Frames received between `start` and `end`."""
        ...

    def next_page(self, url: str) -> TelemetryPage:
        """Return the page a previous one's `next_url` names."""
        ...


class ElementSetSource(Protocol):
    """CelesTrak as the fetch sees it."""

    def newest(self) -> dict:
        """Return CatSat's newest element set; raises CelesTrakUnavailable."""
        ...


class FetchProgress(BaseModel):
    """Where the current or last fetch is, for S16's progress line."""

    state: Literal["idle", "fetching", "kept", "stopped"]
    pages: int = 0
    frames: int = 0
    next_request_at: datetime | None = None
    stretch_id: str | None = None
    reason: str | None = None
    """Why the last fetch stopped; its Frames so far are kept as a partial stretch."""


class Fetch:
    """Runs one fetch at a time and reports its progress; the caller runs `run` off the loop."""

    def __init__(
        self,
        telemetry: TelemetrySource,
        element_sets: ElementSetSource,
        store: StretchStore,
        now: Callable[[], datetime],
        pause: Callable[[float], None],
    ) -> None:
        """Fetch from `telemetry` into `store`, waiting with `pause` between requests."""
        self._telemetry = telemetry
        self._element_sets = element_sets
        self._store = store
        self._now = now
        self._pause = pause
        self._lock = Lock()
        self._progress = FetchProgress(state="idle")

    @property
    def progress(self) -> FetchProgress:
        """Return the current or last fetch's progress."""
        with self._lock:
            return self._progress

    def claim(self) -> bool:
        """Mark a fetch as started; return False when one is already running."""
        with self._lock:
            if self._progress.state == "fetching":
                return False
            self._progress = FetchProgress(state="fetching")
            return True

    def run(self) -> None:
        """Fetch the last 14 days of CatSat, page by page, and keep what came, whole or partial."""
        fetched_at = self._now()
        start = fetched_at - STRETCH_SPAN
        frames: list[HeardFrame] = []
        seen: set[tuple[int | None, bytes]] = set()
        reason: str | None = None
        try:
            page = self._telemetry.first_page(CATSAT_NORAD_ID, start, fetched_at)
            while True:
                for frame in page.frames:
                    key = (frame.observation_id, frame.frame)
                    if key not in seen:
                        seen.add(key)
                        frames.append(frame)
                self._report(pages=self.progress.pages + 1, frames=len(frames))
                if page.next_url is None:
                    break
                self._report(next_request_at=self._now() + REQUEST_GAP)
                self._pause(REQUEST_GAP.total_seconds())
                page = self._telemetry.next_page(page.next_url)
        except SatnogsUnavailable as error:
            reason = str(error)
        if not frames:
            # Refused before any Frame came: there is nothing to keep, only the reason.
            self._report(
                state="stopped",
                reason=reason or "SatNOGS has no CatSat Frames for these 14 days",
                next_request_at=None,
            )
            return
        element_set = None
        try:
            element_set = self._element_sets.newest()
        except CelesTrakUnavailable as error:
            logger.warning("The stretch is kept without an orbit: %s", error)
        frames.sort(key=lambda frame: frame.received_at)
        stretch = Stretch(
            id=f"catsat-{fetched_at:%Y%m%dT%H%M%SZ}",
            fetched_at=fetched_at,
            start=start,
            end=fetched_at,
            frame_count=len(frames),
            partial_reason=reason,
            element_set=element_set,
            stations=_stations(frames),
        )
        self._store.keep(stretch, frames)
        with self._lock:
            self._progress = self._progress.model_copy(
                update={
                    "state": "stopped" if reason else "kept",
                    "stretch_id": stretch.id,
                    "reason": reason,
                    "next_request_at": None,
                }
            )

    def _report(self, **update: object) -> None:
        with self._lock:
            self._progress = self._progress.model_copy(update=update)


def _stations(frames: list[HeardFrame]) -> list[Station]:
    """Each observer that heard the stretch, once, placed by its grid locator when it gives one."""
    stations = []
    for observer in sorted({frame.observer for frame in frames}):
        locator = observer_locator(observer)
        position = None if locator is None else locator_position(locator)
        stations.append(
            Station(
                observer=observer,
                latitude_deg=None if position is None else position.latitude_deg,
                longitude_deg=None if position is None else position.longitude_deg,
            )
        )
    return stations
