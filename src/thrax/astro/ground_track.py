"""The ground track and the orbit path: two ways to draw where the spacecraft goes."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from thrax.astro.frames import GeodeticPosition, geodetic_position, teme_to_earth_fixed
from thrax.astro.propagation import Orbit


def ground_track(orbit: Orbit, times: Sequence[datetime]) -> list[GeodeticPosition]:
    """Return the point under the spacecraft at each time, with the Earth turning beneath it.

    Raises PropagationError if SGP4 fails at any of the times.
    """
    return [
        geodetic_position(teme_to_earth_fixed(orbit.state_at(when).position_km, when))
        for when in times
    ]


def orbit_path(orbit: Orbit, *, at: datetime, step: timedelta) -> list[GeodeticPosition]:
    """Return one orbit from `at`, every `step` and a last point one period on.

    Every point is rotated by the Earth's angle at `at`, so this is the orbit's shape as seen at
    that moment: a ring around the Earth rather than a track across it. Raises PropagationError
    if SGP4 fails.
    """
    period = orbit.period()
    steps = int(period / step)
    times = [at + step * index for index in range(steps + 1) if step * index < period]
    times.append(at + period)
    return [
        geodetic_position(teme_to_earth_fixed(orbit.state_at(when).position_km, at))
        for when in times
    ]
