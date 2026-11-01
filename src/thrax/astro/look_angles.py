"""Where the spacecraft is in a ground station's sky: elevation, azimuth and range."""

import math
from dataclasses import dataclass
from datetime import datetime

from thrax.astro.frames import (
    WGS84_EQUATORIAL_RADIUS_KM,
    WGS84_FLATTENING,
    GeodeticPosition,
    teme_to_earth_fixed,
)
from thrax.astro.sun import sun_position
from thrax.astro.vector import Vector

_WGS84_ECCENTRICITY_SQUARED = WGS84_FLATTENING * (2 - WGS84_FLATTENING)
_COMPASS_POINTS = (
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
)  # fmt: skip


@dataclass(frozen=True)
class LookAngles:
    """The spacecraft seen from a station, geometric, with no atmospheric refraction.

    Elevation is in degrees above the horizon, azimuth in degrees clockwise from north, and range
    is the straight-line distance in km.
    """

    elevation_deg: float
    azimuth_deg: float
    range_km: float


def earth_fixed_position(location: GeodeticPosition) -> Vector:
    """Return the Earth-fixed position in km of a point given on the WGS-84 ellipsoid."""
    latitude = math.radians(location.latitude_deg)
    longitude = math.radians(location.longitude_deg)
    prime_vertical_radius = WGS84_EQUATORIAL_RADIUS_KM / math.sqrt(
        1 - _WGS84_ECCENTRICITY_SQUARED * math.sin(latitude) ** 2
    )
    distance_from_axis = (prime_vertical_radius + location.altitude_km) * math.cos(latitude)
    return Vector(
        x=distance_from_axis * math.cos(longitude),
        y=distance_from_axis * math.sin(longitude),
        z=(prime_vertical_radius * (1 - _WGS84_ECCENTRICITY_SQUARED) + location.altitude_km)
        * math.sin(latitude),
    )


def look_angles(station: GeodeticPosition, spacecraft_earth_fixed_km: Vector) -> LookAngles:
    """Return the look angles from a station to a spacecraft's Earth-fixed position.

    "Up" is the WGS-84 normal at the station, which leans up to 0.19° from the line to the
    Earth's centre; `docs/notes/look-angles.md` measures what that does to elevation.
    """
    station_km = earth_fixed_position(station)
    dx = spacecraft_earth_fixed_km.x - station_km.x
    dy = spacecraft_earth_fixed_km.y - station_km.y
    dz = spacecraft_earth_fixed_km.z - station_km.z
    latitude = math.radians(station.latitude_deg)
    longitude = math.radians(station.longitude_deg)
    sin_lat, cos_lat = math.sin(latitude), math.cos(latitude)
    sin_lon, cos_lon = math.sin(longitude), math.cos(longitude)

    east = -sin_lon * dx + cos_lon * dy
    north = -sin_lat * cos_lon * dx - sin_lat * sin_lon * dy + cos_lat * dz
    up = cos_lat * cos_lon * dx + cos_lat * sin_lon * dy + sin_lat * dz
    range_km = math.sqrt(dx**2 + dy**2 + dz**2)

    return LookAngles(
        elevation_deg=math.degrees(math.atan2(up, math.hypot(east, north))),
        azimuth_deg=math.degrees(math.atan2(east, north)) % 360,
        range_km=range_km,
    )


def sun_elevation_deg(place: GeodeticPosition, utc: datetime) -> float:
    """Return how high the Sun is over `place` at `utc`, with no refraction; negative at night."""
    return look_angles(place, teme_to_earth_fixed(sun_position(utc), utc)).elevation_deg


def compass_point(azimuth_deg: float) -> str:
    """Return the 16-point compass name of an azimuth.

    Each point spans 22.5° centred on its own direction, so N covers 348.75° to 11.25°.
    """
    return _COMPASS_POINTS[math.floor((azimuth_deg % 360) / 22.5 + 0.5) % 16]
