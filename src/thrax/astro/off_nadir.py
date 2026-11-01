"""Off nadir: how far from straight down the spacecraft must look to see a place on the ground."""

import math

from thrax.astro.frames import WGS84_EQUATORIAL_RADIUS_KM
from thrax.astro.vector import Vector


def elevation_at_off_nadir_deg(*, off_nadir_deg: float, altitude_km: float) -> float:
    """Return the elevation, seen from the ground, at which the spacecraft looks `off_nadir_deg`.

    The law of sines in the triangle of the Earth's centre, the place and the spacecraft gives
    R cos E = (R + h) sin η. The Earth is a sphere with the WGS-84 equatorial radius, as in the
    footprint's hand method. Raises ValueError when the line at that angle misses the Earth.
    """
    ratio = (WGS84_EQUATORIAL_RADIUS_KM + altitude_km) / WGS84_EQUATORIAL_RADIUS_KM
    cosine = ratio * math.sin(math.radians(off_nadir_deg))
    if not 0 <= cosine <= 1:
        raise ValueError(f"At {altitude_km} km a look {off_nadir_deg}° off nadir misses the Earth")
    return math.degrees(math.acos(cosine))


def off_nadir_deg(spacecraft_km: Vector, ground_km: Vector) -> float:
    """Return the angle between straight down and the line to a place, both Earth-fixed in km."""
    down = Vector(-spacecraft_km.x, -spacecraft_km.y, -spacecraft_km.z)
    sight = Vector(
        ground_km.x - spacecraft_km.x, ground_km.y - spacecraft_km.y, ground_km.z - spacecraft_km.z
    )
    cosine = (down.x * sight.x + down.y * sight.y + down.z * sight.z) / (
        down.magnitude() * sight.magnitude()
    )
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
