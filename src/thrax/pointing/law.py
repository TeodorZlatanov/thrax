"""The pointing law: which way each ADCS mode turns the body, and which axes carry what.

The Onboard Software steers by it and the catch-up settles by it, so both mean the same attitude.
It is given directions and knows nothing of where they come from.
"""

from enum import IntEnum

from thrax.pointing.rotation import X_AXIS, Vec3, cross, dot, norm, scale, subtract, unit

ARRAYS_AXIS: Vec3 = (0.0, 0.0, 1.0)
"""The solar arrays' normal, the way their cells face."""
IMAGER_AXIS: Vec3 = (0.0, 0.0, -1.0)
"""Where the imager looks, and the boresight of the S-band patch beside it."""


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
) -> tuple[Vec3, Vec3, Vec3] | None:
    """Return where the body's X, Y and Z axes should point in `mode`, in the directions' frame.

    SUN puts +Z at the Sun and +X as near the orbit normal as it can go. NADIR puts -Z at the
    nadir and +X along the velocity. TARGET puts -Z at `target` and +X as near the velocity as it
    can go, or is NADIR without one. Without an orbit SUN picks any +X, and NADIR has no target.
    In DETUMBLE nothing is pointed.
    """
    if mode is AdcsMode.TARGET and target is not None and velocity is not None:
        z = scale(target, -1)
        x = _perpendicular(velocity, z)
    elif mode is AdcsMode.SUN:
        z = sun
        normal = cross(velocity, nadir) if velocity is not None and nadir is not None else None
        x = _perpendicular(normal, z)
    elif mode in (AdcsMode.NADIR, AdcsMode.TARGET) and nadir is not None and velocity is not None:
        z = scale(nadir, -1)
        x = _perpendicular(velocity, z)
    else:
        return None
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
