"""Station conflicts: the overlaps Flight Dynamics predicts, and what the Operator chose."""

import logging
from typing import Protocol

import httpx2
from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError

logger = logging.getLogger(__name__)


class ConflictingPass(BaseModel):
    """One of the two Passes that want the station at once."""

    spacecraft: int
    pass_id: str
    aos: AwareDatetime
    los: AwareDatetime
    max_elevation_deg: float
    next_aos: AwareDatetime | None
    """The spacecraft's next Pass over any other usable station, None if none is predicted."""


class PredictedConflict(BaseModel):
    """Two spacecraft in one station's view at once, the earlier AOS first."""

    id: str
    station_id: str
    overlap_start: AwareDatetime
    overlap_end: AwareDatetime
    passes: tuple[ConflictingPass, ConflictingPass]


class ConflictSource(Protocol):
    """Where predicted Station conflicts come from: Flight Dynamics, or a fake in tests."""

    def read(self) -> list[PredictedConflict] | None:
        """Return the conflicts of the next 24 hours; None when they can't be read."""
        ...


_CONFLICTS = TypeAdapter(list[PredictedConflict])


class FlightDynamicsConflicts:
    """Flight Dynamics' `/station-conflicts`."""

    def __init__(self, base_url: str, *, timeout_s: float = 2.0) -> None:
        """Read Flight Dynamics at `base_url`, such as `http://flight_dynamics:8002`."""
        self._url = f"{base_url.rstrip('/')}/station-conflicts"
        self._timeout_s = timeout_s

    def read(self) -> list[PredictedConflict] | None:
        """Return the conflicts of the next 24 hours; None when they can't be read."""
        try:
            response = httpx2.get(self._url, timeout=self._timeout_s)
            response.raise_for_status()
            return _CONFLICTS.validate_json(response.content)
        except (httpx2.HTTPError, ValidationError) as error:
            logger.warning("Flight Dynamics' station conflicts can't be read (%s)", error)
            return None
