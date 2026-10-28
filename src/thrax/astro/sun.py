"""Where the Sun is: overhead, for the day/night line, and in space, for eclipses."""

import math
from dataclasses import dataclass
from datetime import datetime

from thrax.astro.frames import greenwich_mean_sidereal_time
from thrax.astro.time import julian_date
from thrax.astro.vector import Vector

AU_KM = 149_597_870.7
_J2000_JULIAN_DATE = 2451545.0


@dataclass(frozen=True)
class SubsolarPoint:
    """The point on the Earth with the Sun straight overhead, in degrees."""

    latitude_deg: float
    longitude_deg: float


def sun_position(utc: datetime) -> Vector:
    """Return the Sun's position from the Earth's centre in km, on the equator of date.

    It is the Astronomical Almanac's low-precision formula, good to about 0.01° in direction
    between 1950 and 2050. The frame differs from TEME only by nutation, a few arcseconds.
    """
    whole_day, day_fraction = julian_date(utc)
    days = (whole_day - _J2000_JULIAN_DATE) + day_fraction
    mean_longitude = math.radians(280.460 + 0.9856474 * days)
    mean_anomaly = math.radians(357.528 + 0.9856003 * days)
    ecliptic_longitude = (
        mean_longitude
        + math.radians(1.915) * math.sin(mean_anomaly)
        + math.radians(0.020) * math.sin(2 * mean_anomaly)
    )
    obliquity = math.radians(23.439 - 0.0000004 * days)
    distance_km = AU_KM * (
        1.00014 - 0.01671 * math.cos(mean_anomaly) - 0.00014 * math.cos(2 * mean_anomaly)
    )
    return Vector(
        distance_km * math.cos(ecliptic_longitude),
        distance_km * math.cos(obliquity) * math.sin(ecliptic_longitude),
        distance_km * math.sin(obliquity) * math.sin(ecliptic_longitude),
    )


def subsolar_point(utc: datetime) -> SubsolarPoint:
    """Return where the Sun is overhead, from `sun_position`, so about 0.01° accurate."""
    sun = sun_position(utc)
    right_ascension = math.atan2(sun.y, sun.x)
    declination = math.asin(sun.z / sun.magnitude())
    # The Sun is overhead where the Earth has turned its right ascension under it.
    longitude = math.degrees(right_ascension - greenwich_mean_sidereal_time(utc))
    return SubsolarPoint(
        latitude_deg=math.degrees(declination),
        longitude_deg=(longitude + 180) % 360 - 180,
    )
