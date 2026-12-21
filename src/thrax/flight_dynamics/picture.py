"""What the 3D view is drawn from: where the spacecraft is, and where each ADCS mode points it.

Every direction is in TEME, the frame Housekeeping's quaternion turns the body into. The attitudes
come from the same pointing law the Onboard Software steers by, so the ground expects what the
spacecraft does.
"""

import math
from collections.abc import Sequence
from datetime import datetime, timedelta

from pydantic import BaseModel

from thrax.astro.eclipse import shadow
from thrax.astro.frames import (
    GeodeticPosition,
    geodetic_position,
    greenwich_mean_sidereal_time,
    teme_to_earth_fixed,
)
from thrax.astro.look_angles import earth_fixed_position, look_angles
from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.astro.vector import Vector
from thrax.pointing.law import AdcsMode, target_axes
from thrax.pointing.rotation import (
    Quaternion,
    Vec3,
    axis_angle,
    from_axes,
    subtract,
    to_inertial,
    unit,
)
from thrax.spacecraft_model.figures import ModelName, load_spacecraft_model

MOST_MOMENTS = 121
SHORTEST_STEP_S = 5


class SpacecraftShape(BaseModel):
    """What the spacecraft looks like, and the most its arrays give."""

    model: ModelName
    size_mm: tuple[float, float, float]
    """X by Y by Z; +Y is the array face and -Z the imager's."""
    wing_width_mm: float
    wing_length_mm: float
    solar_generation_w: float
    has_imager: bool

    @classmethod
    def of(cls, model: ModelName, *, has_imager: bool) -> SpacecraftShape:
        """Take the figures from the model's file."""
        figures = load_spacecraft_model(model)
        return cls(
            model=model,
            size_mm=figures.attitude.body.size_mm,
            wing_width_mm=figures.wings.width_mm,
            wing_length_mm=figures.wings.length_mm,
            solar_generation_w=figures.power.solar_generation.watts,
            has_imager=has_imager,
        )


class Place(BaseModel):
    """A place on the ground, as ADCS_TARGET takes it."""

    latitude_deg: float
    longitude_deg: float


class ExpectedAttitudes(BaseModel):
    """The attitude each ADCS mode asks for, as (w, x, y, z) from the body to TEME."""

    sun: Quaternion
    nadir: Quaternion
    """Following the Sun about the imager's axis."""
    nadir_along_track: Quaternion
    """As NADIR holds for an Image."""
    target: Quaternion | None
    """At the place asked about; None with no place, or while it is below the horizon."""


class Moment(BaseModel):
    """One moment of the stretch."""

    utc: datetime
    position_km: Vec3
    velocity_km_per_s: Vec3
    sun_direction: Vec3
    """A unit vector toward the Sun."""
    in_eclipse: bool
    earth_rotation_deg: float
    """How far the Earth has turned: the angle from TEME's X to Greenwich."""
    latitude_deg: float
    longitude_deg: float
    attitudes: ExpectedAttitudes


def step_s(ahead_s: int) -> int:
    """Return the seconds between moments: 5, or more to keep a long stretch to 121 of them."""
    return max(SHORTEST_STEP_S, math.ceil(ahead_s / (MOST_MOMENTS - 1)))


def moments(
    orbit: Orbit, start: datetime, ahead_s: int, place: GeodeticPosition | None
) -> Sequence[Moment]:
    """Return the stretch from `start`, its last moment at or just past `ahead_s` later."""
    step = step_s(ahead_s)
    count = math.ceil(ahead_s / step) + 1
    return [_moment(orbit, start + timedelta(seconds=step * n), place) for n in range(count)]


def sun_direction(utc: datetime) -> Vec3:
    """Return the unit vector toward the Sun, which needs no orbit."""
    return unit(_components(sun_position(utc)))


def earth_rotation_deg(utc: datetime) -> float:
    """Return how far the Earth has turned from TEME's X."""
    return math.degrees(greenwich_mean_sidereal_time(utc))


def _moment(orbit: Orbit, utc: datetime, place: GeodeticPosition | None) -> Moment:
    state = orbit.state_at(utc)
    position, velocity = _components(state.position_km), _components(state.velocity_km_per_s)
    earth_fixed = teme_to_earth_fixed(state.position_km, utc)
    under = geodetic_position(earth_fixed)
    sun, travel = sun_direction(utc), unit(velocity)
    nadir = unit(subtract((0.0, 0.0, 0.0), position))

    def attitude(
        mode: AdcsMode, sight: Vec3 | None = None, *, along_track: bool = False
    ) -> Quaternion:
        axes = target_axes(mode, sun, nadir, travel, sight, along_track=along_track)
        assert axes is not None
        return from_axes(*axes)

    target = None
    if place is not None and look_angles(place, earth_fixed).elevation_deg > 0:
        target = attitude(AdcsMode.TARGET, unit(subtract(_in_teme(place, utc), position)))
    return Moment(
        utc=utc,
        position_km=position,
        velocity_km_per_s=velocity,
        sun_direction=sun,
        in_eclipse=shadow(state.position_km, sun_position(utc)).in_eclipse,
        earth_rotation_deg=earth_rotation_deg(utc),
        latitude_deg=under.latitude_deg,
        longitude_deg=under.longitude_deg,
        attitudes=ExpectedAttitudes(
            sun=attitude(AdcsMode.SUN),
            nadir=attitude(AdcsMode.NADIR),
            nadir_along_track=attitude(AdcsMode.NADIR, along_track=True),
            target=target,
        ),
    )


def _in_teme(place: GeodeticPosition, utc: datetime) -> Vec3:
    turned = axis_angle((0.0, 0.0, 1.0), greenwich_mean_sidereal_time(utc))
    return to_inertial(turned, _components(earth_fixed_position(place)))


def _components(vector: Vector) -> Vec3:
    return (vector.x, vector.y, vector.z)
