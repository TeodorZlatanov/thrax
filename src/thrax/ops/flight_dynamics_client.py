"""What the ops service reads from Flight Dynamics: the element set, and the places to image."""

import logging
from datetime import datetime
from typing import Literal, Protocol

import httpx2
from pydantic import BaseModel, ValidationError

logger = logging.getLogger(__name__)


class ElementSetAge(BaseModel):
    """The element set's age, and how far Flight Dynamics trusts predictions from it."""

    age_hours: float
    staleness: Literal["nominal", "warning", "alarm"]
    """Past 3 days a warning, past 7 an alarm, as Flight Dynamics decides it."""


class ElementSetInUse(BaseModel):
    """The element set Flight Dynamics predicts from, as CelesTrak gave it, and when it came."""

    omm: dict
    fetched_at: datetime


class AreaOfInterest(BaseModel):
    """A place the Operator wants Images of, as Flight Dynamics read it from its file."""

    id: str
    name: str
    latitude_deg: float
    longitude_deg: float


class ImagingOpportunity(BaseModel):
    """A window in which an Area of Interest is sunlit and within the off-nadir limit."""

    id: str
    area_id: str
    start: datetime
    end: datetime
    best_at: datetime


class PredictedPass(BaseModel):
    """A predicted Pass, as the Pass plan weighs it."""

    id: str
    station_id: str
    aos: datetime
    los: datetime
    max_elevation_deg: float
    maintenance: dict | None
    """The station's maintenance window it falls in, so it can't be used; None when it can."""


class FlightDynamicsSource(Protocol):
    """Flight Dynamics as the ops service sees it, or a fake in tests."""

    def element_set_age(self) -> ElementSetAge | None:
        """Return the element set's age; None with no element set, or when unreadable."""
        ...

    def element_set_in_use(self) -> ElementSetInUse | None:
        """Return the element set itself; None with no element set, or when unreadable."""
        ...

    def areas_of_interest(self) -> list[AreaOfInterest] | None:
        """Return the Areas of Interest; None when unreadable."""
        ...

    def imaging_opportunities(self) -> list[ImagingOpportunity] | None:
        """Return the Imaging Opportunities still to end; None before any or when unreadable."""
        ...

    def passes(self) -> list[PredictedPass] | None:
        """Return the Passes of the next 24 hours; None before any or when unreadable."""
        ...


class FlightDynamicsClient:
    """Reads Flight Dynamics' `/element-set` over HTTP."""

    def __init__(self, base_url: str, *, timeout_s: float = 2.0) -> None:
        """Read Flight Dynamics at `base_url`, such as `http://flight_dynamics:8002`."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def _get(self, path: str) -> object:
        """Return `path`'s answer; None when Flight Dynamics can't be read."""
        try:
            response = httpx2.get(f"{self._base_url}{path}", timeout=self._timeout_s)
            response.raise_for_status()
            return response.json()
        except (httpx2.HTTPError, ValueError) as error:
            logger.warning("Flight Dynamics' %s can't be read (%s)", path, error)
            return None

    def _read[Read: BaseModel](self, model: type[Read]) -> Read | None:
        answer = self._get("/element-set")
        if not isinstance(answer, dict) or answer.get("kind") != "element_set":
            return None
        try:
            return model.model_validate(answer)
        except ValidationError as error:
            logger.warning("Flight Dynamics' /element-set isn't what ops reads (%s)", error)
            return None

    def element_set_age(self) -> ElementSetAge | None:
        """Return the element set's age; None with no element set, or when unreadable."""
        return self._read(ElementSetAge)

    def element_set_in_use(self) -> ElementSetInUse | None:
        """Return the element set itself; None with no element set, or when unreadable."""
        return self._read(ElementSetInUse)

    def areas_of_interest(self) -> list[AreaOfInterest] | None:
        """Return the Areas of Interest; None when unreadable."""
        answer = self._get("/targets")
        try:
            return _Areas.model_validate(answer).areas
        except ValidationError as error:
            logger.warning("Flight Dynamics' /targets isn't what ops reads (%s)", error)
            return None

    def imaging_opportunities(self) -> list[ImagingOpportunity] | None:
        """Return the Imaging Opportunities still to end; None before any or when unreadable."""
        answer = self._get("/imaging-opportunities")
        if not isinstance(answer, dict) or answer.get("kind") != "opportunities":
            return None
        try:
            return _Opportunities.model_validate(answer).opportunities
        except ValidationError as error:
            logger.warning("Flight Dynamics' opportunities aren't what ops reads (%s)", error)
            return None

    def passes(self) -> list[PredictedPass] | None:
        """Return the Passes of the next 24 hours; None before any or when unreadable."""
        answer = self._get("/passes")
        if not isinstance(answer, dict) or answer.get("kind") != "passes":
            return None
        try:
            return _Passes.model_validate(answer).passes
        except ValidationError as error:
            logger.warning("Flight Dynamics' /passes isn't what ops reads (%s)", error)
            return None


class _Passes(BaseModel):
    passes: list[PredictedPass]


class _Areas(BaseModel):
    areas: list[AreaOfInterest]


class _Opportunities(BaseModel):
    opportunities: list[ImagingOpportunity]
