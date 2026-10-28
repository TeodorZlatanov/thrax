"""SGP4 propagation of an OMM element set, the orbit model the element sets are made for."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from sgp4 import omm
from sgp4.api import Satrec

from thrax.astro.orbital_period import semi_major_axis_from_mean_motion, two_body_period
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
        mean_motion = element_set["MEAN_MOTION"]
        if not isinstance(mean_motion, str | int | float):
            raise ValueError(f"MEAN_MOTION is not a number: {mean_motion!r}")
        self._mean_motion_rev_per_day = float(mean_motion)

    def state_at(self, utc: datetime) -> TemeState:
        """Return the TEME state at an aware UTC time; raises PropagationError if SGP4 fails."""
        whole_day, day_fraction = julian_date(utc)
        error, position, velocity = self._satellite.sgp4(whole_day, day_fraction)
        if error:
            raise PropagationError(f"SGP4 error code {error} at {utc.isoformat()}")
        return TemeState(position_km=Vector(*position), velocity_km_per_s=Vector(*velocity))

    def period(self) -> timedelta:
        """Return the two-body period of the element set's mean motion.

        SGP4's own orbit takes a few seconds longer, as `docs/notes/orbital-period.md` measures.
        """
        semi_major_axis_km = semi_major_axis_from_mean_motion(
            mean_motion_rev_per_day=self._mean_motion_rev_per_day
        )
        return timedelta(seconds=two_body_period(semi_major_axis_km=semi_major_axis_km))
