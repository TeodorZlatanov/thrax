"""The ADCS: the Onboard Software's attitude control, run once a second from perfect sensors.

DETUMBLE slows the body with the magnetorquers by B-dot. SUN, NADIR and TARGET point it with the
wheels by a PD law, and dump the wheels' momentum with the magnetorquers when one fills. The gains
and the reasons for them are in `docs/notes/wheel-momentum.md`.
"""

import math
from dataclasses import dataclass
from enum import IntEnum
from typing import Protocol

from thrax.sim.onboard.target import TargetSight
from thrax.sim.rotation import (
    X_AXIS,
    Z_AXIS,
    ZERO,
    Quaternion,
    Vec3,
    add,
    angle_between,
    cross,
    dot,
    from_axes,
    multiply,
    norm,
    rotation_vector,
    scale,
    subtract,
    unit,
)

NATURAL_FREQUENCY_RAD_S = 0.05
"""The pointing loop's natural frequency: a 90° slew settles in about 4 minutes, well inside 5."""
DAMPING_RATIO = 0.9
SLEW_RATE_RAD_S = math.radians(1.0)
"""The fastest a slew turns, well below the 3 °/s that would call DETUMBLE."""
B_DOT_GAIN = 1.0e6
"""In A·m² per T/s: high enough that each magnetorquer runs at its limit until the hand-over."""
DUMP_GAIN = 0.01
"""In 1/s: the dump's torque, as a share of the stored momentum per second, before clipping."""


class AdcsMode(IntEnum):
    """What the ADCS is trying to do, beside the Mode; the values Housekeeping carries."""

    DETUMBLE = 1
    SUN = 2
    NADIR = 3
    TARGET = 4
    """The imager at a point on the ground, following it; NADIR while it is below the horizon."""


class AttitudeReadings(Protocol):
    """What the ADCS's sensors read, all perfect and in the body frame, in SI units."""

    @property
    def body_rate_rad_s(self) -> Vec3:
        """The gyros: the body's rotation relative to the inertial frame."""
        ...

    @property
    def magnetic_field_t(self) -> Vec3:
        """The magnetometer, in tesla; zero without an orbit."""
        ...

    @property
    def sun_direction(self) -> Vec3:
        """The Sun's unit direction, from the onboard Sun model in eclipse."""
        ...

    @property
    def nadir_direction(self) -> Vec3 | None:
        """The unit direction to the Earth's centre; None without an orbit."""
        ...

    @property
    def velocity_direction(self) -> Vec3 | None:
        """The unit direction of travel; None without an orbit."""
        ...

    @property
    def orbit_rate_rad_s(self) -> float:
        """How fast the spacecraft goes round the Earth; zero without an orbit."""
        ...

    @property
    def quaternion(self) -> Quaternion:
        """The attitude, from the inertial frame to the body."""
        ...

    @property
    def wheel_speed_rad_s(self) -> Vec3:
        """Each wheel's speed, along +X, +Y and +Z."""
        ...


@dataclass(frozen=True)
class AdcsFigures:
    """What the ADCS knows of the hardware, in SI units, from the spacecraft model file."""

    inertia_kg_m2: Vec3
    wheel_inertia_kg_m2: float
    wheel_momentum_nms: float
    wheel_torque_nm: float
    dipole_am2: float
    detumble_above_rad_s: float
    detumble_until_rad_s: float
    dump_above: float
    """The share of a wheel's momentum above which a dump starts."""
    dump_until: float
    """The share every wheel must be below for a dump to end."""
    unresponsive_below_rad_s: float
    """A wheel commanded to turn but held below this speed isn't answering."""
    unresponsive_after_s: int
    """How long a wheel must not answer before the magnetorquers steer its axis instead."""


@dataclass(frozen=True)
class AdcsCommand:
    """The actuator commands for the next second."""

    wheel_torque_nm: Vec3 = ZERO
    dipole_am2: Vec3 = ZERO


@dataclass(frozen=True)
class AdcsDecision:
    """One second's decision: the mode it is in now, whether it is dumping, and the commands."""

    mode: AdcsMode
    dumping: bool
    command: AdcsCommand


def decide(
    mode: AdcsMode,
    dumping: bool,
    readings: AttitudeReadings,
    figures: AdcsFigures,
    unresponsive: tuple[bool, bool, bool] = (False, False, False),
    target: TargetSight | None = None,
) -> AdcsDecision:
    """Decide this second's mode and actuator commands from the sensors.

    Above the detumble rate, from any mode, it enters DETUMBLE; in DETUMBLE below the hand-over
    rate, it goes to SUN. TARGET aims at `target`, the line of sight to its point. In SUN, on the
    axis of a wheel marked `unresponsive`, the magnetorquers steer as well, as far as the field
    allows. The wheel is still commanded, so one that answers again is seen to, and the fallback
    ends.
    """
    rate = norm(readings.body_rate_rad_s)
    if rate > figures.detumble_above_rad_s:
        mode = AdcsMode.DETUMBLE
    elif mode is AdcsMode.DETUMBLE and rate < figures.detumble_until_rad_s:
        mode = AdcsMode.SUN
    if mode is AdcsMode.DETUMBLE:
        return AdcsDecision(mode, False, AdcsCommand(dipole_am2=_b_dot(readings, figures)))
    fullest = max(abs(speed) for speed in readings.wheel_speed_rad_s) * figures.wheel_inertia_kg_m2
    share = fullest / figures.wheel_momentum_nms
    dumping = share > figures.dump_above or (dumping and share >= figures.dump_until)
    dipole = _dump(readings, figures) if dumping else ZERO
    torque = _point(mode, readings, figures, dipole, target)
    # SUN is the safe pointing: only it is held on fewer than three wheels. NADIR needs all three.
    if mode is AdcsMode.SUN and any(unresponsive):
        dipole = _steer_with_magnetorquers(torque, unresponsive, dipole, readings, figures)
        torque = _point(mode, readings, figures, dipole, target)
    return AdcsDecision(mode, dumping, AdcsCommand((torque[0], torque[1], torque[2]), dipole))


def _steer_with_magnetorquers(
    wheel_torque: Vec3,
    unresponsive: tuple[bool, bool, bool],
    dipole: Vec3,
    readings: AttitudeReadings,
    figures: AdcsFigures,
) -> Vec3:
    """Return a dipole whose torque, m x B, gives the body what the unresponsive wheels would.

    A wheel's torque T turns the body by -T. The dipole (B x τ) / |B|² gives the part of τ across
    the field; along the field nothing can, and the working wheels take up the rest next second.
    It adds to any dump's dipole, scaled down as a whole to the magnetorquers' limit.
    """
    field = readings.magnetic_field_t
    strength_squared = dot(field, field)
    if strength_squared == 0:
        return dipole
    wanted = tuple(
        -torque if out else 0.0 for torque, out in zip(wheel_torque, unresponsive, strict=True)
    )
    steering = scale(cross(field, (wanted[0], wanted[1], wanted[2])), 1 / strength_squared)
    total = add(dipole, steering)
    largest = max(abs(component) for component in total)
    return total if largest <= figures.dipole_am2 else scale(total, figures.dipole_am2 / largest)


def target_axes(
    mode: AdcsMode,
    sun: Vec3,
    nadir: Vec3 | None,
    velocity: Vec3 | None,
    target: Vec3 | None = None,
) -> tuple[Vec3, Vec3, Vec3] | None:
    """Return where the body's X, Y and Z axes should point in `mode`, in the readings' frame.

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


def pointing_error_rad(
    mode: AdcsMode, readings: AttitudeReadings, target: TargetSight | None = None
) -> float:
    """Return the angle between the mode's pointing axis and its target.

    +Z and the Sun in SUN, as in DETUMBLE, where it is reported but nothing is pointed. -Z and the
    nadir in NADIR; with no orbit to give the nadir, it is zero. -Z and the line of sight in
    TARGET, or the nadir while the point is below the horizon.
    """
    if mode is AdcsMode.TARGET and target is not None:
        return angle_between(scale(Z_AXIS, -1), target.direction)
    if mode in (AdcsMode.NADIR, AdcsMode.TARGET):
        nadir = readings.nadir_direction
        return 0.0 if nadir is None else angle_between(scale(Z_AXIS, -1), nadir)
    return sun_angle_rad(readings)


def commanded_rate_rad_s(
    mode: AdcsMode, readings: AttitudeReadings, target: TargetSight | None = None
) -> Vec3:
    """Return the rate, in the body frame, the mode turns the body at once settled on its target.

    TARGET turns with its line of sight. NADIR turns once an orbit, as TARGET does while its point
    is below the horizon. Every other mode holds still, as does NADIR with no orbit.
    """
    if mode is AdcsMode.TARGET and target is not None:
        return target.rate_rad_s
    if mode in (AdcsMode.NADIR, AdcsMode.TARGET):
        axes = target_axes(
            mode, readings.sun_direction, readings.nadir_direction, readings.velocity_direction
        )
        if axes is not None:
            # The nadir frame turns about the orbit normal, which is its +Y.
            return scale(axes[1], readings.orbit_rate_rad_s)
    return ZERO


def sun_angle_rad(readings: AttitudeReadings) -> float:
    """Return the angle between +Z, the solar arrays' normal, and the Sun."""
    return angle_between(Z_AXIS, readings.sun_direction)


def _b_dot(readings: AttitudeReadings, figures: AdcsFigures) -> Vec3:
    """Oppose the field's turning in the body frame, -ω x B, each magnetorquer at its limit.

    The field's own turning along the orbit is left out: at the orbit's rate it is a twentieth of
    the hand-over rate.
    """
    turning = cross(readings.body_rate_rad_s, readings.magnetic_field_t)
    return (
        _clip(B_DOT_GAIN * turning[0], figures.dipole_am2),
        _clip(B_DOT_GAIN * turning[1], figures.dipole_am2),
        _clip(B_DOT_GAIN * turning[2], figures.dipole_am2),
    )


def _dump(readings: AttitudeReadings, figures: AdcsFigures) -> Vec3:
    """Return a dipole whose torque, m x B, opposes the wheels' momentum across the field.

    Along h x B / |B|², scaled down as a whole so no magnetorquer passes its limit and the torque
    keeps its direction.
    """
    field = readings.magnetic_field_t
    strength_squared = dot(field, field)
    if strength_squared == 0:
        return ZERO
    momentum = scale(readings.wheel_speed_rad_s, figures.wheel_inertia_kg_m2)
    dipole = scale(cross(momentum, field), DUMP_GAIN / strength_squared)
    largest = max(abs(component) for component in dipole)
    return dipole if largest <= figures.dipole_am2 else scale(dipole, figures.dipole_am2 / largest)


def _point(
    mode: AdcsMode,
    readings: AttitudeReadings,
    figures: AdcsFigures,
    dipole: Vec3,
    target: TargetSight | None,
) -> Vec3:
    """Return the wheel torques that turn the body onto its target by a PD law.

    The rate it aims for is the target's own turning plus a share of the error, capped at the
    slew rate, so a large slew turns at a steady rate. The gyroscopic torque and the
    magnetorquers' own are cancelled, which perfect sensors allow.
    """
    rate = readings.body_rate_rad_s
    sight = None if target is None else target.direction
    axes = target_axes(
        mode, readings.sun_direction, readings.nadir_direction, readings.velocity_direction, sight
    )
    aim = ZERO
    if axes is not None:
        error = rotation_vector(from_axes(*axes))
        aim = scale(error, NATURAL_FREQUENCY_RAD_S / (2 * DAMPING_RATIO))
        if norm(aim) > SLEW_RATE_RAD_S:
            aim = scale(unit(aim), SLEW_RATE_RAD_S)
    if axes is not None:
        aim = add(aim, commanded_rate_rad_s(mode, readings, target))
    inertia = figures.inertia_kg_m2
    gain = 2 * DAMPING_RATIO * NATURAL_FREQUENCY_RAD_S
    wanted = scale(multiply(inertia, subtract(aim, rate)), gain)
    if mode is AdcsMode.TARGET and target is not None:
        # Following a point, the aim speeds up through the pass; a PD law alone lags it by 2°.
        wanted = add(wanted, multiply(inertia, target.acceleration_rad_s2))
    momentum = add(
        multiply(inertia, rate), scale(readings.wheel_speed_rad_s, figures.wheel_inertia_kg_m2)
    )
    # The body turns by the torques on it, I dw/dt = m x B - T - w x H; solve for the wheels' T.
    torque = subtract(
        subtract(cross(dipole, readings.magnetic_field_t), cross(rate, momentum)), wanted
    )
    return (
        _clip(torque[0], figures.wheel_torque_nm),
        _clip(torque[1], figures.wheel_torque_nm),
        _clip(torque[2], figures.wheel_torque_nm),
    )


def _perpendicular(wanted: Vec3 | None, z: Vec3) -> Vec3:
    """Return the unit vector nearest `wanted` at right angles to unit `z`."""
    if wanted is not None:
        across = subtract(wanted, scale(z, dot(wanted, z)))
        if norm(across) > 1e-6:
            return unit(across)
    # Nothing wanted, or along z: any perpendicular does, from the axis furthest from z.
    axis = X_AXIS if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
    return unit(subtract(axis, scale(z, dot(axis, z))))


def _clip(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))
