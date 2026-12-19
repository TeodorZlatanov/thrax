"""The fleet as the ops service knows it: read from Flight Dynamics, which keeps it."""

import logging
from typing import Protocol

import httpx2
from pydantic import TypeAdapter, ValidationError

from thrax.fleet.registry import BALKAN_2, Fleet, FleetSpacecraft
from thrax.ops.logbook import LIVE

logger = logging.getLogger(__name__)

_FLEET = TypeAdapter(list[FleetSpacecraft])


class FleetSource(Protocol):
    """Where the fleet comes from: Flight Dynamics, or a fake in tests."""

    def read(self) -> Fleet | None:
        """Return every spacecraft, flying and retired; None when it can't be read."""
        ...


class FleetClient:
    """Reads Flight Dynamics' `/fleet` over HTTP."""

    def __init__(self, base_url: str, *, timeout_s: float = 2.0) -> None:
        """Read Flight Dynamics at `base_url`, such as `http://flight_dynamics:8002`."""
        self._url = f"{base_url.rstrip('/')}/fleet"
        self._timeout_s = timeout_s

    def read(self) -> Fleet | None:
        """Return every spacecraft, flying and retired; None when it can't be read."""
        try:
            response = httpx2.get(self._url, timeout=self._timeout_s)
            response.raise_for_status()
            return _FLEET.validate_json(response.content)
        except (httpx2.HTTPError, ValidationError) as error:
            logger.warning("Flight Dynamics' fleet can't be read (%s)", error)
            return None


class KnownFleet:
    """The fleet as last read, which the records are told apart by."""

    def __init__(self, source: FleetSource) -> None:
        """Know the fleet `source` gives; before its first answer, know nothing of it."""
        self._source = source
        self._spacecraft: dict[str, FleetSpacecraft] = {}

    def refresh(self) -> list[FleetSpacecraft]:
        """Read the fleet again, keeping the last one when it can't be read; return it."""
        fleet = self._source.read()
        if fleet is not None:
            self._spacecraft = {each.mission: each for each in fleet}
        return list(self._spacecraft.values())

    @property
    def is_known(self) -> bool:
        """Whether Flight Dynamics has answered since this service started."""
        return bool(self._spacecraft)

    def of_mission(self, mission: str) -> FleetSpacecraft | None:
        """Return the spacecraft whose Live Mission `mission` is, asking again for a new one."""
        if mission not in self._spacecraft:
            self.refresh()
        return self._spacecraft.get(mission)

    def live_missions(self) -> list[str]:
        """Return every spacecraft's Live Mission, retired ones too, BALKAN-2-SIM's always."""
        if not self._spacecraft:
            self.refresh()
        return sorted({LIVE, *self._spacecraft})


def others(fleet: list[FleetSpacecraft]) -> list[FleetSpacecraft]:
    """Return the spacecraft beside BALKAN-2-SIM, whose services are always there."""
    return [each for each in fleet if each.norad_id != BALKAN_2]
