"""Where the Sun is overhead, for the day/night line and, later, eclipses."""

import math
from dataclasses import dataclass
from datetime import datetime

from thrax.astro.frames import greenwich_mean_sidereal_time
from thrax.astro.time import julian_date

_J2000_JULIAN_DATE = 2451545.0


@dataclass(frozen=True)
class SubsolarPoint:
    """The point on the Earth with the Sun straight overhead, in degrees."""

    latitude_deg: float
    longitude_deg: float


def subsolar_point(utc: datetime) -> SubsolarPoint:
    """Return where the Sun is overhead, by the Astronomical Almanac's low-precision formula.

    The formula is good to about 0.01° between 1950 and 2050, far finer than the day/night line
    needs.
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
    right_ascension = math.atan2(
        math.cos(obliquity) * math.sin(ecliptic_longitude), math.cos(ecliptic_longitude)
    )
    declination = math.asin(math.sin(obliquity) * math.sin(ecliptic_longitude))
    # The Sun is overhead where the Earth has turned its right ascension under it.
    longitude = math.degrees(right_ascension - greenwich_mean_sidereal_time(utc))
    return SubsolarPoint(
        latitude_deg=math.degrees(declination),
        longitude_deg=(longitude + 180) % 360 - 180,
    )
