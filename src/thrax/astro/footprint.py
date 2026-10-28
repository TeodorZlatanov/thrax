"""The footprint: the circle of Earth from which the spacecraft is above a given elevation."""

import math

from thrax.astro.frames import WGS84_EQUATORIAL_RADIUS_KM


def footprint_radius_deg(*, altitude_km: float, elevation_mask_deg: float = 0) -> float:
    """Return the footprint's radius as the angle at the Earth's centre, in degrees.

    At the edge the line of sight leaves the ground at `elevation_mask_deg`; at 0 it grazes the
    horizon and meets the Earth's radius at a right angle. The Earth is a sphere with the WGS-84
    equatorial radius, as in the hand method, and `altitude_km` is measured above that sphere.
    Raises ValueError for a negative altitude or a mask below the horizon.
    """
    if altitude_km < 0:
        raise ValueError(f"A footprint needs an altitude above the ground, not {altitude_km} km")
    if elevation_mask_deg < 0:
        raise ValueError(f"An elevation mask can't be below the horizon: {elevation_mask_deg}°")
    mask = math.radians(elevation_mask_deg)
    ratio = WGS84_EQUATORIAL_RADIUS_KM * math.cos(mask) / (WGS84_EQUATORIAL_RADIUS_KM + altitude_km)
    return max(0.0, math.degrees(math.acos(ratio) - mask))
