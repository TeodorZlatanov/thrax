"""Where a line of sight from the spacecraft meets the ground: the centre of an Image."""

import math
from dataclasses import dataclass

from thrax.astro.frames import (
    WGS84_EQUATORIAL_RADIUS_KM,
    WGS84_FLATTENING,
    EarthFixedState,
    GeodeticPosition,
    geodetic_position,
)
from thrax.astro.vector import Vector

_WGS84_POLAR_RADIUS_KM = WGS84_EQUATORIAL_RADIUS_KM * (1 - WGS84_FLATTENING)


@dataclass(frozen=True)
class GroundPoint:
    """The point on the WGS-84 ellipsoid a line of sight meets, and how it was seen."""

    position: GeodeticPosition
    slant_range_km: float
    """From the spacecraft to the point."""
    heading_deg: float
    """The ground track's direction there, clockwise from north: where the scene runs."""


def ground_point(spacecraft: EarthFixedState, look: Vector) -> GroundPoint | None:
    """Return where `look`, a unit direction in the Earth-fixed frame, first meets the Earth.

    Stretching the polar axis by the ellipsoid's flattening turns the ellipsoid into a sphere,
    so the meeting point is the nearer root of a quadratic. None when the line misses the Earth.
    """
    stretch = WGS84_EQUATORIAL_RADIUS_KM / _WGS84_POLAR_RADIUS_KM
    position = spacecraft.position_km
    p = (position.x, position.y, position.z * stretch)
    d = (look.x, look.y, look.z * stretch)
    a = sum(each**2 for each in d)
    b = 2 * sum(pi * di for pi, di in zip(p, d, strict=True))
    c = sum(each**2 for each in p) - WGS84_EQUATORIAL_RADIUS_KM**2
    discriminant = b**2 - 4 * a * c
    if discriminant < 0:
        return None
    distance = (-b - math.sqrt(discriminant)) / (2 * a)
    if distance <= 0:
        return None
    met = Vector(
        x=position.x + distance * look.x,
        y=position.y + distance * look.y,
        z=position.z + distance * look.z,
    )
    geodetic = geodetic_position(met)
    latitude = math.radians(geodetic.latitude_deg)
    longitude = math.radians(geodetic.longitude_deg)
    velocity = spacecraft.velocity_km_per_s
    east = -math.sin(longitude) * velocity.x + math.cos(longitude) * velocity.y
    north = (
        -math.sin(latitude) * math.cos(longitude) * velocity.x
        - math.sin(latitude) * math.sin(longitude) * velocity.y
        + math.cos(latitude) * velocity.z
    )
    return GroundPoint(
        position=GeodeticPosition(
            latitude_deg=geodetic.latitude_deg, longitude_deg=geodetic.longitude_deg, altitude_km=0
        ),
        slant_range_km=distance,
        heading_deg=math.degrees(math.atan2(east, north)) % 360,
    )
