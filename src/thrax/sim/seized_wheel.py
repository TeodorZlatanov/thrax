"""How fast pointing drifts once a reaction wheel seizes, in closed form (F40).

The seized wheel's momentum passes into the body, which starts turning about that axis at
ω₀ = J·ω_wheel / I. With no wheel to soak it, the constant disturbance torque τ then speeds the
turn up at τ / I. About that one axis, the angle from where the body pointed is

    θ(t) = ω₀·t + ½·(τ / I)·t²

The pointing error is the size of θ. The flown Simulator differs: the other wheels and the
magnetorquers still act, and the axes couple, which `docs/notes/seized-wheel-drift.md` measures.
"""

import math


def starting_rate_rad_s(
    wheel_speed_rad_s: float, wheel_inertia: float, body_inertia: float
) -> float:
    """Return the body's turning rate the wheel's momentum gives it when the wheel stops dead."""
    return wheel_inertia * wheel_speed_rad_s / body_inertia


def drift_angle_rad(t_s: float, rate_rad_s: float, torque_nm: float, inertia: float) -> float:
    """Return the angle turned `t_s` after the seizure, from the starting rate and the torque."""
    return rate_rad_s * t_s + 0.5 * torque_nm / inertia * t_s**2


def time_to_drift_s(limit_rad: float, rate_rad_s: float, torque_nm: float, inertia: float) -> float:
    """Return the first time the angle's size reaches `limit_rad`, on whichever side.

    Each side is a quadratic, ½·a·t² + ω₀·t ∓ limit = 0; the answer is the smallest positive root.
    Raises ValueError when the angle never reaches the limit, which needs no torque and no rate.
    """
    acceleration = torque_nm / inertia
    roots = []
    for target in (limit_rad, -limit_rad):
        if acceleration == 0:
            if rate_rad_s != 0:
                roots.append(target / rate_rad_s)
            continue
        discriminant = rate_rad_s**2 + 2 * acceleration * target
        if discriminant < 0:
            continue
        for sign in (1, -1):
            roots.append((-rate_rad_s + sign * math.sqrt(discriminant)) / acceleration)
    ahead = [t for t in roots if t > 0]
    if not ahead:
        raise ValueError("The body never drifts that far")
    return min(ahead)
