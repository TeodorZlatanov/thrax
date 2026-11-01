"""SatNOGS DB's telemetry API: the Frames SatNOGS's stations heard from one satellite.

Its data are CC BY-SA 4.0. It wants the operator's own token, and allows 6 requests a minute.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

import httpx2
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

SATNOGS_DB_URL = "https://db.satnogs.org"
CATSAT_NORAD_ID = 60246


class SatnogsUnavailable(Exception):
    """SatNOGS DB didn't give a page of Frames; the message says why, in the Operator's words."""


@dataclass(frozen=True)
class HeardFrame:
    """One Frame as SatNOGS kept it: its bytes, when it was received, and who heard it."""

    frame: bytes
    received_at: datetime
    observation_id: int | None
    observer: str


@dataclass(frozen=True)
class TelemetryPage:
    """One page of Frames, and the address of the next, or None after the last."""

    frames: list[HeardFrame]
    next_url: str | None


class _Record(BaseModel):
    frame: str
    timestamp: datetime
    observation_id: int | None = None
    observer: str = ""


class _Page(BaseModel):
    results: list[_Record]
    next: str | None = None


class SatnogsDb:
    """Reads SatNOGS DB's `/api/telemetry/`, one request per call: the caller owns the pacing."""

    def __init__(
        self,
        token: str,
        base_url: str = SATNOGS_DB_URL,
        *,
        timeout_s: float = 30.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Ask SatNOGS DB at `base_url` with `token`; tests hand in a `transport` that answers."""
        self._token = token
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._transport = transport

    def first_page(self, norad_id: int, start: datetime, end: datetime) -> TelemetryPage:
        """Return the first page of `norad_id`'s Frames received between `start` and `end`."""
        return self._page(
            f"{self._base_url}/api/telemetry/",
            {
                "satellite": str(norad_id),
                "start": start.isoformat().replace("+00:00", "Z"),
                "end": end.isoformat().replace("+00:00", "Z"),
                "format": "json",
            },
        )

    def next_page(self, url: str) -> TelemetryPage:
        """Return the page at `url`, a previous page's `next_url`."""
        return self._page(url, None)

    def _page(self, url: str, params: dict[str, str] | None) -> TelemetryPage:
        try:
            with httpx2.Client(transport=self._transport, timeout=self._timeout_s) as client:
                response = client.get(
                    url, params=params, headers={"Authorization": f"Token {self._token}"}
                )
        except httpx2.TimeoutException as error:
            raise SatnogsUnavailable("SatNOGS isn't answering") from error
        except httpx2.HTTPError as error:
            raise SatnogsUnavailable(f"SatNOGS can't be reached ({error})") from error
        if response.status_code in (401, 403):
            raise SatnogsUnavailable("SatNOGS refused the token")
        if response.status_code == 429:
            raise SatnogsUnavailable("SatNOGS asked Thrax to slow down")
        if response.status_code != 200:
            raise SatnogsUnavailable(f"SatNOGS answered {response.status_code}")
        try:
            page = _Page.model_validate(response.json())
            frames = [
                HeardFrame(
                    frame=bytes.fromhex(record.frame),
                    received_at=record.timestamp,
                    observation_id=record.observation_id,
                    observer=record.observer,
                )
                for record in page.results
            ]
        except (ValueError, ValidationError) as error:
            logger.warning("SatNOGS's telemetry page isn't what Thrax reads (%s)", error)
            raise SatnogsUnavailable("SatNOGS's answer couldn't be read") from error
        return TelemetryPage(frames=frames, next_url=page.next)
