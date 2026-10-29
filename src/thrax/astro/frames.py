"""From SGP4's inertial frame to latitude, longitude and altitude over the rotating Earth."""

import math
from dataclasses import dataclass
from datetime import datetime

from thrax.astro.propagation import TemeState
from thrax.astro.time import julian_date
from thrax.astro.vector import Vector

WGS84_EQUATORIAL_RADIUS_KM = 6378.137
WGS84_FLATTENING = 1 / 298.257223563
_WGS84_ECCENTRICITY_SQUARED = WGS84_FLATTENING * (2 - WGS84_FLATTENING)
_J2000_JULIAN_DATE = 2451545.0
EARTH_ROTATION_RAD_PER_S = 7.292115e-5


@dataclass(frozen=True)
class GeodeticPosition:
    """A point above the Earth: latitude and longitude in degrees, altitude in km."""

    latitude_deg: float
    longitude_deg: float
    altitude_km: float


def greenwich_mean_sidereal_time(utc: datetime) -> float:
    """Return the Earth's rotation angle in radians, by the IAU 1982 formula SGP4 assumes.

    UTC stands in for UT1. They differ by under 0.9 s, which moves longitude by under 0.004°.
    """
    whole_day, day_fraction = julian_date(utc)
    centuries = ((whole_day - _J2000_JULIAN_DATE) + day_fraction) / 36525
    seconds = (
        67310.54841
        + (876600 * 3600 + 8640184.812866) * centuries
        + 0.093104 * centuries**2
        - 6.2e-6 * centuries**3
    )
    # 240 sidereal-time seconds make one degree.
    return math.radians(seconds / 240) % (2 * math.pi)


def teme_to_earth_fixed(position_km: Vector, utc: datetime) -> Vector:
    """Rotate a TEME position into the Earth-fixed frame by Greenwich mean sidereal time.

    Polar motion is left out on purpose; it moves BALKAN-2 by about 12 m (2026-10-28 values).
    """
    angle = greenwich_mean_sidereal_time(utc)
    cosine, sine = math.cos(angle), math.sin(angle)
    return Vector(
        x=cosine * position_km.x + sine * position_km.y,
        y=-sine * position_km.x + cosine * position_km.y,
        z=position_km.z,
    )


@dataclass(frozen=True)
class EarthFixedState:
    """Position in km and velocity in km/s in the Earth-fixed frame, which turns with the Earth."""

    position_km: Vector
    velocity_km_per_s: Vector


def teme_state_to_earth_fixed(teme: TemeState, utc: datetime) -> EarthFixedState:
    """Rotate a TEME state into the Earth-fixed frame, taking the Earth's turning off the velocity.

    Seen from the turning Earth, a point at rest in TEME moves by the cross product -ω x r, with
    ω along the Earth's axis. Polar motion is left out, as in `teme_to_earth_fixed`.
    """
    position = teme_to_earth_fixed(teme.position_km, utc)
    rotated_velocity = teme_to_earth_fixed(teme.velocity_km_per_s, utc)
    return EarthFixedState(
        position_km=position,
        velocity_km_per_s=Vector(
            x=rotated_velocity.x + EARTH_ROTATION_RAD_PER_S * position.y,
            y=rotated_velocity.y - EARTH_ROTATION_RAD_PER_S * position.x,
            z=rotated_velocity.z,
        ),
    )


def geodetic_position(earth_fixed_km: Vector) -> GeodeticPosition:
    """Return latitude, longitude and altitude on the WGS-84 ellipsoid, by fixed-point iteration."""
    distance_from_axis = math.hypot(earth_fixed_km.x, earth_fixed_km.y)
    latitude = math.atan2(earth_fixed_km.z, distance_from_axis * (1 - _WGS84_ECCENTRICITY_SQUARED))
    altitude = 0.0
    # Converges to well under a millimetre within a few rounds at orbital altitudes.
    for _ in range(10):
        prime_vertical_radius = WGS84_EQUATORIAL_RADIUS_KM / math.sqrt(
            1 - _WGS84_ECCENTRICITY_SQUARED * math.sin(latitude) ** 2
        )
        altitude = distance_from_axis / math.cos(latitude) - prime_vertical_radius
        latitude = math.atan2(
            earth_fixed_km.z,
            distance_from_axis
            * (
                1
                - _WGS84_ECCENTRICITY_SQUARED
                * prime_vertical_radius
                / (prime_vertical_radius + altitude)
            ),
        )
    return GeodeticPosition(
        latitude_deg=math.degrees(latitude),
        longitude_deg=math.degrees(math.atan2(earth_fixed_km.y, earth_fixed_km.x)),
        altitude_km=altitude,
    )


def spherical_position(earth_fixed_km: Vector) -> GeodeticPosition:
    """Return latitude, longitude and altitude over a spherical Earth, the version done by hand.

    The sphere has WGS-84's equatorial radius, so altitude is too low by up to 21 km near the
    poles, and latitude is geocentric, which is up to 0.18° off the geodetic latitude at
    BALKAN-2's altitude.
    """
    distance_from_axis = math.hypot(earth_fixed_km.x, earth_fixed_km.y)
    return GeodeticPosition(
        latitude_deg=math.degrees(math.atan2(earth_fixed_km.z, distance_from_axis)),
        longitude_deg=math.degrees(math.atan2(earth_fixed_km.y, earth_fixed_km.x)),
        altitude_km=earth_fixed_km.magnitude() - WGS84_EQUATORIAL_RADIUS_KM,
    )
