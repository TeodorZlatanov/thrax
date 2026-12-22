"""What the ops service reads from the Ground Station Emulator: contact, and the pass log."""

import logging
from datetime import datetime
from typing import Protocol

import httpx2
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)

PASSES_READ = 100
"""How many of the newest logged passes each read asks for: the pass log's most."""


class SbandInContact(BaseModel):
    """An S-band station's S-band link in contact."""

    link_margin_db: float
    frames_received: int
    frames_lost: int


class InContact(BaseModel):
    """A station in contact now, and when its Pass began."""

    station_id: str
    station_name: str
    aos: datetime
    frames_received: int
    """The spacecraft's Frames it has heard this Pass."""
    sband: SbandInContact | None = None
    """The S-band link, when the station can receive S-band; None otherwise."""
    carries_commands: bool = False
    """Whether it is the uplink station, the one a Command sent now goes up through."""


class FinishedPass(BaseModel):
    """A Pass from the pass log, with the totals its LOS entry gives."""

    station_id: str
    station_name: str
    aos: datetime
    los: datetime
    frames_received: int
    frames_lost: int
    best_link_margin_db: float
    cut: bool


class StationsSource(Protocol):
    """The Ground Station Emulator as the ops service sees it, or a fake in tests."""

    def in_contact(self) -> list[InContact] | None:
        """Return the stations in contact now, or None when the emulator can't be read."""
        ...

    def finished_passes(self) -> list[FinishedPass] | None:
        """Return the newest logged passes, or None when the emulator can't be read."""
        ...


class _Contact(BaseModel):
    links: list[InContact]
    uplink_station: str | None = None


class StationsClient:
    """Reads the Ground Station Emulator's `/contact` and `/passes` over HTTP."""

    def __init__(self, base_url: str, *, timeout_s: float = 2.0) -> None:
        """Read the emulator at `base_url`, such as `http://stations:8003`."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def _get(self, path: str) -> object | None:
        try:
            response = httpx2.get(f"{self._base_url}{path}", timeout=self._timeout_s)
            response.raise_for_status()
            return response.json()
        except (httpx2.HTTPError, ValueError) as error:
            logger.warning("The Ground Station Emulator can't be read at %s (%s)", path, error)
            return None

    def in_contact(self) -> list[InContact] | None:
        """Return the stations in contact now, or None when the emulator can't be read."""
        answer = self._get("/contact")
        if answer is None:
            return None
        try:
            contact = _Contact.model_validate(answer)
        except ValidationError as error:
            logger.warning("The emulator's /contact isn't what ops reads (%s)", error)
            return None
        return [
            link.model_copy(update={"carries_commands": link.station_id == contact.uplink_station})
            for link in contact.links
        ]

    def finished_passes(self) -> list[FinishedPass] | None:
        """Return the newest logged passes, or None when the emulator can't be read."""
        answer = self._get(f"/passes?limit={PASSES_READ}")
        if not isinstance(answer, list):
            return None
        try:
            return [FinishedPass.model_validate(entry) for entry in answer]
        except ValidationError as error:
            logger.warning("The emulator's /passes isn't what ops reads (%s)", error)
            return None
