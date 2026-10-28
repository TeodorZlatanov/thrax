"""Eclipses: when the spacecraft is in the Earth's shadow, taken as a cylinder."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.propagation import Orbit
from thrax.astro.search import crossing
from thrax.astro.sun import sun_position
from thrax.astro.vector import Vector

EARTH_RADIUS_KM = 6378.137
SAMPLE_STEP = timedelta(seconds=30)


@dataclass(frozen=True)
class Shadow:
    """Where the spacecraft is against the Earth's shadow, in km.

    `sunward_km` is its distance along the Sun's direction from the Earth's centre, negative on
    the night side. `axis_distance_km` is its distance from the line through the Earth's centre
    towards the Sun, which is the shadow cylinder's axis.
    """

    sunward_km: float
    axis_distance_km: float

    @property
    def in_eclipse(self) -> bool:
        """Whether the spacecraft is behind the Earth and inside the cylinder."""
        return self.sunward_km < 0 and self.axis_distance_km < EARTH_RADIUS_KM

    def depth_km(self) -> float:
        """Return how far inside the shadow the spacecraft is: positive in eclipse.

        On the day side it is kept below zero, so the sign changes only at the shadow's edge and
        bisection between a sunlit and a dark sample finds that edge.
        """
        if self.sunward_km >= 0:
            return -EARTH_RADIUS_KM - self.sunward_km
        return EARTH_RADIUS_KM - self.axis_distance_km


@dataclass(frozen=True)
class Eclipse:
    """One eclipse, from entry to exit.

    An eclipse already under way when the search starts, or still under way when it ends, is
    cut there, and `cut_at_start` or `cut_at_end` says so.
    """

    entry: datetime
    exit: datetime
    cut_at_start: bool
    cut_at_end: bool


def shadow(spacecraft_km: Vector, sun_km: Vector) -> Shadow:
    """Return where a position is against the shadow, both in the same inertial frame."""
    sun_distance = sun_km.magnitude()
    toward_sun = Vector(sun_km.x / sun_distance, sun_km.y / sun_distance, sun_km.z / sun_distance)
    sunward = (
        spacecraft_km.x * toward_sun.x
        + spacecraft_km.y * toward_sun.y
        + spacecraft_km.z * toward_sun.z
    )
    off_axis = Vector(
        spacecraft_km.x - sunward * toward_sun.x,
        spacecraft_km.y - sunward * toward_sun.y,
        spacecraft_km.z - sunward * toward_sun.z,
    )
    return Shadow(sunward_km=sunward, axis_distance_km=off_axis.magnitude())


def find_eclipses(
    orbit: Orbit, *, start: datetime, end: datetime, step: timedelta = SAMPLE_STEP
) -> list[Eclipse]:
    """Return the eclipses between two times, in time order.

    The shadow is sampled every `step`, then entry and exit are narrowed to 0.1 s by bisection.
    A 30 s step can't miss an eclipse of a low orbit unless its beta angle is near the shadow's
    edge, as `docs/notes/eclipse.md` explains. Raises PropagationError if SGP4 fails.
    """
    sample_count = int((end - start) / step) + 1
    times = [start + step * index for index in range(sample_count)]
    if times[-1] < end:
        times.append(end)

    def depth(utc: datetime) -> float:
        return shadow(orbit.state_at(utc).position_km, sun_position(utc)).depth_km()

    dark = [depth(when) > 0 for when in times]
    eclipses = []
    index = 0
    while index < len(times):
        if not dark[index]:
            index += 1
            continue
        first = index
        while index + 1 < len(times) and dark[index + 1]:
            index += 1
        last = index
        cut_at_start = first == 0
        cut_at_end = last == len(times) - 1
        eclipses.append(
            Eclipse(
                entry=times[0] if cut_at_start else crossing(times[first - 1], times[first], depth),
                exit=times[-1] if cut_at_end else crossing(times[last], times[last + 1], depth),
                cut_at_start=cut_at_start,
                cut_at_end=cut_at_end,
            )
        )
        index += 1
    return eclipses
