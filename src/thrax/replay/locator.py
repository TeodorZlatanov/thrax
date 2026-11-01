"""Where a SatNOGS station is, from the Maidenhead grid locator its observer name ends with."""

import re

from thrax.astro.frames import GeodeticPosition

_LOCATOR = re.compile(r"^([A-R]{2})(\d{2})([A-X]{2})?$", re.IGNORECASE)


def locator_position(locator: str) -> GeodeticPosition | None:
    """Return the centre of a 4- or 6-character Maidenhead square; None for anything else.

    A field is 20° by 10°, a square 2° by 1°, a subsquare 5' by 2.5', so a 6-character locator
    places a station within about 5 km.
    """
    found = _LOCATOR.match(locator.strip())
    if found is None:
        return None
    field, square, subsquare = found.groups()
    longitude = (ord(field[0].upper()) - ord("A")) * 20 - 180 + int(square[0]) * 2
    latitude = (ord(field[1].upper()) - ord("A")) * 10 - 90 + int(square[1])
    if subsquare is None:
        longitude += 1.0
        latitude += 0.5
    else:
        longitude += (ord(subsquare[0].lower()) - ord("a")) * 5 / 60 + 2.5 / 60
        latitude += (ord(subsquare[1].lower()) - ord("a")) * 2.5 / 60 + 1.25 / 60
    return GeodeticPosition(latitude_deg=latitude, longitude_deg=longitude, altitude_km=0.0)


def observer_locator(observer: str) -> str | None:
    """The locator in a SatNOGS observer name, `KB9JHU-EM69uf`; None when it has none."""
    _, dash, locator = observer.rpartition("-")
    return locator if dash and _LOCATOR.match(locator) else None
