"""Time scales the orbit maths needs, from an aware UTC datetime."""

from datetime import UTC, datetime

from sgp4.api import jday


def julian_date(utc: datetime) -> tuple[float, float]:
    """Return the Julian date as (whole part, fraction), the split that keeps it precise.

    Raises ValueError for a naive datetime, which would silently be read as local time.
    """
    if utc.tzinfo is None:
        raise ValueError("Orbit maths needs an aware UTC datetime")
    utc = utc.astimezone(UTC)
    seconds = utc.second + utc.microsecond / 1e6
    return jday(utc.year, utc.month, utc.day, utc.hour, utc.minute, seconds)
