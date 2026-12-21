"""Where a ground point is as the ADCS sees it: TARGET's aim, from the GPS and the attitude.

The Onboard Software can't use the shared astronomy, so the few lines it needs are here: the
point on the WGS 84 ellipsoid, turned into the inertial frame by the sidereal angle.
"""

import math
from dataclasses import dataclass
from typing import Protocol

from thrax.pointing.rotation import (
    IDENTITY,
    Quaternion,
    Vec3,
    cross,
    dot,
    norm,
    scale,
    subtract,
    to_body,
    unit,
)

EQUATORIAL_RADIUS_KM = 6378.137
ECCENTRICITY_SQUARED = 0.00669437999014
"""WGS 84's first eccentricity, squared."""
EARTH_ROTATION_RAD_S = 7.292115e-5
GRAVITATIONAL_PARAMETER_KM3_S2 = 398600.4418


class NavigationReadings(Protocol):
    """Where the spacecraft is and how it is turned: the GPS receiver's and the attitude's."""

    @property
    def position_km(self) -> Vec3 | None:
        """The position in the inertial frame; None without an orbit."""
        ...

    @property
    def velocity_km_per_s(self) -> Vec3 | None:
        """The velocity in the inertial frame; None without an orbit."""
        ...

    @property
    def sidereal_angle_rad(self) -> float:
        """How far the Earth has turned: the angle from the inertial frame's X to Greenwich."""
        ...

    @property
    def quaternion(self) -> Quaternion:
        """The attitude, from the inertial frame to the body."""
        ...


@dataclass(frozen=True)
class Navigation:
    """Where the spacecraft is, read by a body lying along the inertial frame's own axes."""

    position_km: Vec3
    velocity_km_per_s: Vec3
    sidereal_angle_rad: float
    quaternion: Quaternion = IDENTITY


@dataclass(frozen=True)
class GroundTarget:
    """A point on the ground TARGET points the imager at."""

    latitude_deg: float
    longitude_deg: float


@dataclass(frozen=True)
class TargetSight:
    """The direction to the target in the body frame, and how fast that direction turns."""

    direction: Vec3
    """A unit vector."""
    rate_rad_s: Vec3
    """The line of sight's turning relative to the inertial frame, in the body frame."""
    acceleration_rad_s2: Vec3
    """How fast that turning changes: near the point it climbs to 0.8 °/s within a minute."""


def target_sight(target: GroundTarget, readings: NavigationReadings) -> TargetSight | None:
    """Return the line of sight to `target`; None below its horizon, or without an orbit."""
    position, velocity = readings.position_km, readings.velocity_km_per_s
    if position is None or velocity is None:
        return None
    angle = readings.sidereal_angle_rad
    ground = _to_inertial(_earth_fixed(target), angle)
    up = _to_inertial(_vertical(target), angle)
    toward = subtract(position, ground)
    if dot(toward, up) <= 0:
        return None
    sight = scale(toward, -1)
    # The point is carried round by the Earth. For the line of sight d, the turning is
    # w = d x d' / |d|², and its change w' = d x d'' / |d|² - 2 (d . d') w / |d|².
    spin = (0.0, 0.0, EARTH_ROTATION_RAD_S)
    ground_velocity = cross(spin, ground)
    ground_acceleration = cross(spin, ground_velocity)
    gravity = scale(position, -GRAVITATIONAL_PARAMETER_KM3_S2 / norm(position) ** 3)
    closing = subtract(ground_velocity, velocity)
    squared = dot(sight, sight)
    turning = scale(cross(sight, closing), 1 / squared)
    change = subtract(
        scale(cross(sight, subtract(ground_acceleration, gravity)), 1 / squared),
        scale(turning, 2 * dot(sight, closing) / squared),
    )
    q = readings.quaternion
    return TargetSight(to_body(q, unit(sight)), to_body(q, turning), to_body(q, change))


def _earth_fixed(target: GroundTarget) -> Vec3:
    latitude = math.radians(target.latitude_deg)
    longitude = math.radians(target.longitude_deg)
    radius = EQUATORIAL_RADIUS_KM / math.sqrt(1 - ECCENTRICITY_SQUARED * math.sin(latitude) ** 2)
    return (
        radius * math.cos(latitude) * math.cos(longitude),
        radius * math.cos(latitude) * math.sin(longitude),
        radius * (1 - ECCENTRICITY_SQUARED) * math.sin(latitude),
    )


def _vertical(target: GroundTarget) -> Vec3:
    latitude = math.radians(target.latitude_deg)
    longitude = math.radians(target.longitude_deg)
    return (
        math.cos(latitude) * math.cos(longitude),
        math.cos(latitude) * math.sin(longitude),
        math.sin(latitude),
    )


def _to_inertial(earth_fixed: Vec3, angle: float) -> Vec3:
    cosine, sine = math.cos(angle), math.sin(angle)
    x, y, z = earth_fixed
    return (cosine * x - sine * y, sine * x + cosine * y, z)
