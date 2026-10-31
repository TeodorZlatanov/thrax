"""What the ops service reads from Flight Dynamics: the element set in use, and how old it is."""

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


class FlightDynamicsSource(Protocol):
    """Flight Dynamics as the ops service sees it, or a fake in tests."""

    def element_set_age(self) -> ElementSetAge | None:
        """Return the element set's age; None with no element set, or when unreadable."""
        ...

    def element_set_in_use(self) -> ElementSetInUse | None:
        """Return the element set itself; None with no element set, or when unreadable."""
        ...


class FlightDynamicsClient:
    """Reads Flight Dynamics' `/element-set` over HTTP."""

    def __init__(self, base_url: str, *, timeout_s: float = 2.0) -> None:
        """Read Flight Dynamics at `base_url`, such as `http://flight_dynamics:8002`."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def _read[Read: BaseModel](self, model: type[Read]) -> Read | None:
        try:
            response = httpx2.get(f"{self._base_url}/element-set", timeout=self._timeout_s)
            response.raise_for_status()
            answer = response.json()
        except (httpx2.HTTPError, ValueError) as error:
            logger.warning("Flight Dynamics' element set can't be read (%s)", error)
            return None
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
