"""The pointing law: which way each ADCS mode turns the body, and which axes carry what.

The Onboard Software steers by it and the catch-up settles by it, so both mean the same attitude.
It is given directions and knows nothing of where they come from.
"""

import math
from enum import IntEnum

from thrax.pointing.rotation import X_AXIS, Vec3, add, cross, dot, norm, scale, subtract, unit

ARRAYS_AXIS: Vec3 = (0.0, 1.0, 0.0)
"""The solar arrays' normal, the way their cells face: at the side of the imager."""
IMAGER_AXIS: Vec3 = (0.0, 0.0, -1.0)
"""Where the imager looks, and the boresight of the S-band patch beside it.

The imager scans along X: its line of pixels lies along Y.
"""
SLEW_RATE_RAD_S = math.radians(1.0)
"""The fastest a slew turns, and the fastest NADIR is asked to turn after the Sun.

Both at once, as when NADIR catches up after noon, stay below the 3 °/s that would call DETUMBLE.
"""


class AdcsMode(IntEnum):
    """What the ADCS is trying to do, beside the Mode; the values Housekeeping carries."""

    DETUMBLE = 1
    SUN = 2
    NADIR = 3
    TARGET = 4
    """The imager at a point on the ground, following it; NADIR while it is below the horizon."""


def target_axes(
    mode: AdcsMode,
    sun: Vec3,
    nadir: Vec3 | None,
    velocity: Vec3 | None,
    target: Vec3 | None = None,
    *,
    along_track: bool = False,
) -> tuple[Vec3, Vec3, Vec3] | None:
    """Return where the body's X, Y and Z axes should point in `mode`, in the directions' frame.

    SUN puts the arrays at the Sun, and +X as near the orbit normal as it can go. NADIR puts the
    imager at the nadir and turns about its axis to bring the arrays as near the Sun as they can
    go; with `along_track`, as for an Image, it lays the imager's line across the travel instead.
    TARGET puts the imager at `target`, its line always across the travel, or is NADIR without
    one. Without an orbit SUN picks any +X, and NADIR has no target. In DETUMBLE nothing is
    pointed.
    """
    if mode is AdcsMode.SUN:
        normal = cross(velocity, nadir) if velocity is not None and nadir is not None else None
        x = _perpendicular(normal, sun)
        return x, sun, cross(x, sun)
    if mode is AdcsMode.DETUMBLE or nadir is None or velocity is None:
        return None
    if mode is AdcsMode.TARGET and target is not None:
        return _along_track(target, sun, nadir, velocity)
    if along_track:
        return _along_track(nadir, sun, nadir, velocity)
    z = scale(nadir, -1)
    y = _perpendicular(sun, z)
    return cross(y, z), y, z


def nadir_rate_rad_s(
    sun: Vec3,
    nadir: Vec3,
    velocity: Vec3,
    orbit_rate_rad_s: float,
    *,
    along_track: bool = False,
) -> Vec3:
    """Return how fast NADIR's axes turn against the stars, in the directions' frame.

    The orbit turns them once about its normal, and following the Sun turns them about the
    imager's axis too. That turn grows without end as the Sun passes straight overhead, so it is
    held to the slew rate; the body then lags and catches up.
    """
    up = scale(nadir, -1)
    normal = unit(cross(up, velocity))
    orbit = scale(normal, orbit_rate_rad_s)
    if along_track:
        return orbit
    height = dot(sun, up)
    sun_across_squared = 1 - height**2
    turn = -height * dot(up, cross(sun, cross(orbit, up)))
    if abs(turn) >= SLEW_RATE_RAD_S * sun_across_squared:
        return add(orbit, scale(up, math.copysign(SLEW_RATE_RAD_S, turn)))
    return add(orbit, scale(up, turn / sun_across_squared))


def _along_track(sight: Vec3, sun: Vec3, nadir: Vec3, velocity: Vec3) -> tuple[Vec3, Vec3, Vec3]:
    """Return the axes with the imager along `sight` and its line across the travel.

    Either way round lays the line across; this is the one with the arrays on the Sun's side of
    the orbit's plane. That side holds for weeks, so the body never turns half round mid-scene.
    """
    z = scale(sight, -1)
    sunward = dot(sun, cross(velocity, nadir)) >= 0
    x = _perpendicular(velocity if sunward else scale(velocity, -1), z)
    return x, cross(z, x), z


def _perpendicular(wanted: Vec3 | None, z: Vec3) -> Vec3:
    """Return the unit vector nearest `wanted` at right angles to unit `z`."""
    if wanted is not None:
        across = subtract(wanted, scale(z, dot(wanted, z)))
        if norm(across) > 1e-6:
            return unit(across)
    # Nothing wanted, or along z: any perpendicular does, from the axis furthest from z.
    axis = X_AXIS if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
    return unit(subtract(axis, scale(z, dot(axis, z))))
