"""SGP4 propagation of an OMM element set, the orbit model the element sets are made for."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from sgp4 import omm
from sgp4.api import Satrec

from thrax.astro.time import julian_date
from thrax.astro.vector import Vector


class PropagationError(Exception):
    """SGP4 could not produce a state, e.g. because the orbit has decayed by that time."""


@dataclass(frozen=True)
class TemeState:
    """Position and velocity in the TEME frame, the inertial frame SGP4 works in."""

    position_km: Vector
    velocity_km_per_s: Vector


class Orbit:
    """The orbit of one OMM element set, ready to propagate to any UTC time."""

    def __init__(self, element_set: Mapping[str, object]) -> None:
        """Build the SGP4 satellite; raises KeyError or ValueError on a malformed element set."""
        self._satellite = Satrec()
        omm.initialize(self._satellite, element_set)

    def state_at(self, utc: datetime) -> TemeState:
        """Return the TEME state at an aware UTC time; raises PropagationError if SGP4 fails."""
        whole_day, day_fraction = julian_date(utc)
        error, position, velocity = self._satellite.sgp4(whole_day, day_fraction)
        if error:
            raise PropagationError(f"SGP4 error code {error} at {utc.isoformat()}")
        return TemeState(position_km=Vector(*position), velocity_km_per_s=Vector(*velocity))
