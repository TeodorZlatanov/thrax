"""BALKAN-2-SIM's attitude: a rigid body turned by three reaction wheels and three magnetorquers.

Euler's equations for a body carrying wheels, and the quaternion's kinematics, integrated with
4th-order Runge-Kutta. The wheels sit along the body axes, which are taken as the principal
axes. A wheel's momentum is its inertia times its speed, and its motor's torque changes only
that. The body's own turning about the wheel's axis is left out of the wheel's momentum: it adds
at most a ten-thousandth. Inside a step the actuators and the inertial magnetic field are held;
the field is turned into the body frame at each stage, as the body turns under it.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from thrax.pointing.rotation import (
    IDENTITY,
    ZERO,
    Quaternion,
    Vec3,
    add,
    cross,
    multiply,
    normalized,
    scale,
    subtract,
    to_body,
    to_inertial,
    unit,
)
from thrax.sim.onboard.adcs import AdcsFigures
from thrax.spacecraft_model.figures import AttitudeModel

STEP_S = 0.1
"""The integration step: ten a second inside each tick (tech.md)."""

RPM = 2 * math.pi / 60
"""Radians a second in one revolution a minute."""


@dataclass(frozen=True)
class AttitudeFigures:
    """The figures the attitude physics runs on, from the spacecraft model file."""

    inertia_kg_m2: Vec3
    wheel_inertia_kg_m2: float
    wheel_top_speed_rad_s: float
    wheel_torque_nm: float
    dipole_am2: float
    disturbance_torque_nm: float

    @property
    def wheel_momentum_nms(self) -> float:
        """The momentum a wheel holds at its top speed."""
        return self.wheel_inertia_kg_m2 * self.wheel_top_speed_rad_s

    @classmethod
    def from_model(cls, model: AttitudeModel) -> AttitudeFigures:
        """Take the attitude figures from the spacecraft model file, without their Provenance."""
        wheels = model.reaction_wheels
        top_speed = wheels.speed_rpm * RPM
        return cls(
            inertia_kg_m2=model.inertia_kg_m2.value,
            wheel_inertia_kg_m2=wheels.momentum_nms / top_speed,
            wheel_top_speed_rad_s=top_speed,
            wheel_torque_nm=wheels.torque_nm,
            dipole_am2=model.magnetorquer_dipole_am2.value,
            disturbance_torque_nm=model.disturbance_torque_nm.value,
        )


def adcs_figures(model: AttitudeModel) -> AdcsFigures:
    """Return what the Onboard Software's ADCS is told of the hardware, from the model file."""
    figures = AttitudeFigures.from_model(model)
    return AdcsFigures(
        inertia_kg_m2=figures.inertia_kg_m2,
        wheel_inertia_kg_m2=figures.wheel_inertia_kg_m2,
        wheel_momentum_nms=figures.wheel_momentum_nms,
        wheel_torque_nm=figures.wheel_torque_nm,
        dipole_am2=figures.dipole_am2,
        detumble_above_rad_s=math.radians(model.detumble_above_deg_per_s.value),
        detumble_until_rad_s=math.radians(model.detumble_until_deg_per_s.value),
        dump_above=model.dump_above_pct.value / 100,
        dump_until=model.dump_until_pct.value / 100,
        unresponsive_below_rad_s=model.unresponsive_wheel_below_rpm.value * 2 * math.pi / 60,
        unresponsive_after_s=round(model.unresponsive_wheel_after_s.value),
    )


@dataclass(frozen=True)
class AttitudeState:
    """Where the body points and how it turns."""

    quaternion: Quaternion = IDENTITY
    """From TEME to the body: a body vector v is q v q* in TEME."""
    body_rate_rad_s: Vec3 = ZERO
    """The body's rotation relative to TEME, in the body frame."""
    wheel_speed_rad_s: Vec3 = ZERO
    """Each wheel's speed, along +X, +Y and +Z."""


@dataclass(frozen=True)
class Actuators:
    """What the Onboard Software commands, held until it commands again."""

    wheel_torque_nm: Vec3 = ZERO
    """The torque each wheel's motor puts on its wheel; the body takes the opposite."""
    dipole_am2: Vec3 = ZERO


AT_REST = Actuators()


def tumbling(rate_rad_s: float) -> AttitudeState:
    """Return the first start's attitude: turning at `rate_rad_s` about a fixed skew axis.

    The axis is (1, 2, 3) in the body, off every principal axis so all three take part, and the
    wheels are at rest.
    """
    return AttitudeState(body_rate_rad_s=scale(unit((1.0, 2.0, 3.0)), rate_rad_s))


def magnetic_torque(dipole_am2: Vec3, field_t: Vec3) -> Vec3:
    """Return the torque in N·m on a dipole in a field, m x B, both in the same frame."""
    return cross(dipole_am2, field_t)


def body_momentum(state: AttitudeState, figures: AttitudeFigures) -> Vec3:
    """Return the angular momentum of the body and its wheels, in the body frame, in N·m·s."""
    return add(
        multiply(figures.inertia_kg_m2, state.body_rate_rad_s),
        scale(state.wheel_speed_rad_s, figures.wheel_inertia_kg_m2),
    )


def carried_wheel_speeds(
    before: AttitudeState,
    figures: AttitudeFigures,
    *,
    quaternion: Quaternion,
    body_rate_rad_s: Vec3,
) -> Vec3:
    """Return the wheels' speeds once they have turned the body from `before` to a new attitude.

    With nothing outside acting, the momentum of the body and its wheels is fixed against the
    stars, so as the body turns under it, it passes from wheel to wheel.
    """
    momentum = to_body(quaternion, to_inertial(before.quaternion, body_momentum(before, figures)))
    in_wheels = subtract(momentum, multiply(figures.inertia_kg_m2, body_rate_rad_s))
    return scale(in_wheels, 1 / figures.wheel_inertia_kg_m2)


def limited(actuators: Actuators, state: AttitudeState, figures: AttitudeFigures) -> Actuators:
    """Return the actuators as the hardware gives them.

    Each wheel's torque is clipped to its motor's limit, and a wheel at its top speed takes no
    torque that would speed it up further. Each magnetorquer's dipole is clipped to its own.
    """
    torques = []
    for torque, speed in zip(actuators.wheel_torque_nm, state.wheel_speed_rad_s, strict=True):
        torque = _clip(torque, figures.wheel_torque_nm)
        if abs(speed) >= figures.wheel_top_speed_rad_s and torque * speed > 0:
            torque = 0.0
        torques.append(torque)
    return Actuators(
        wheel_torque_nm=(torques[0], torques[1], torques[2]),
        dipole_am2=(
            _clip(actuators.dipole_am2[0], figures.dipole_am2),
            _clip(actuators.dipole_am2[1], figures.dipole_am2),
            _clip(actuators.dipole_am2[2], figures.dipole_am2),
        ),
    )


def propagate(
    state: AttitudeState,
    figures: AttitudeFigures,
    actuators: Actuators,
    *,
    field_t: Vec3,
    seconds: float,
    disturbance: bool = True,
) -> AttitudeState:
    """Return the attitude `seconds` later, in steps of at most `STEP_S`.

    `field_t` is the magnetic field in TEME, in tesla. `disturbance` applies the model's constant
    torque about each body axis; the conservation tests leave it out.
    """
    actuators = limited(actuators, state, figures)
    disturbance_nm = figures.disturbance_torque_nm if disturbance else 0.0
    steps = max(1, math.ceil(seconds / STEP_S - 1e-9))
    step = seconds / steps
    vector = _flatten(state)
    for _ in range(steps):
        vector = _runge_kutta(vector, step, figures, actuators, field_t, disturbance_nm)
        vector = _normalize_quaternion(vector)
        # A wheel reaching its top speed mid-tick stops there, as its motor runs out of speed.
        actuators = limited(actuators, _unflatten(vector), figures)
    return _unflatten(vector)


def _derivative(
    vector: Sequence[float],
    figures: AttitudeFigures,
    actuators: Actuators,
    field_t: Vec3,
    disturbance_nm: float,
) -> list[float]:
    q = (vector[0], vector[1], vector[2], vector[3])
    rate = (vector[4], vector[5], vector[6])
    wheels = (vector[7], vector[8], vector[9])
    inertia = figures.inertia_kg_m2
    wheel_inertia = figures.wheel_inertia_kg_m2
    momentum = (
        inertia[0] * rate[0] + wheel_inertia * wheels[0],
        inertia[1] * rate[1] + wheel_inertia * wheels[1],
        inertia[2] * rate[2] + wheel_inertia * wheels[2],
    )
    external = add(
        magnetic_torque(actuators.dipole_am2, to_body(q, field_t)),
        (disturbance_nm, disturbance_nm, disturbance_nm),
    )
    gyroscopic = cross(rate, momentum)
    wheel_torque = actuators.wheel_torque_nm
    rate_change = [
        (external[axis] - wheel_torque[axis] - gyroscopic[axis]) / inertia[axis]
        for axis in range(3)
    ]
    wheel_change = [wheel_torque[axis] / wheel_inertia for axis in range(3)]
    w, x, y, z = q
    quaternion_change = [
        -0.5 * (x * rate[0] + y * rate[1] + z * rate[2]),
        0.5 * (w * rate[0] + y * rate[2] - z * rate[1]),
        0.5 * (w * rate[1] + z * rate[0] - x * rate[2]),
        0.5 * (w * rate[2] + x * rate[1] - y * rate[0]),
    ]
    return quaternion_change + rate_change + wheel_change


def _runge_kutta(
    vector: list[float],
    step: float,
    figures: AttitudeFigures,
    actuators: Actuators,
    field_t: Vec3,
    disturbance_nm: float,
) -> list[float]:
    def at(base: list[float], slope: list[float], fraction: float) -> list[float]:
        return [b + fraction * step * s for b, s in zip(base, slope, strict=True)]

    k1 = _derivative(vector, figures, actuators, field_t, disturbance_nm)
    k2 = _derivative(at(vector, k1, 0.5), figures, actuators, field_t, disturbance_nm)
    k3 = _derivative(at(vector, k2, 0.5), figures, actuators, field_t, disturbance_nm)
    k4 = _derivative(at(vector, k3, 1.0), figures, actuators, field_t, disturbance_nm)
    return [
        v + step / 6 * (a + 2 * b + 2 * c + d)
        for v, a, b, c, d in zip(vector, k1, k2, k3, k4, strict=True)
    ]


def _flatten(state: AttitudeState) -> list[float]:
    return [*state.quaternion, *state.body_rate_rad_s, *state.wheel_speed_rad_s]


def _unflatten(vector: list[float]) -> AttitudeState:
    return AttitudeState(
        quaternion=(vector[0], vector[1], vector[2], vector[3]),
        body_rate_rad_s=(vector[4], vector[5], vector[6]),
        wheel_speed_rad_s=(vector[7], vector[8], vector[9]),
    )


def _normalize_quaternion(vector: list[float]) -> list[float]:
    return [*normalized((vector[0], vector[1], vector[2], vector[3])), *vector[4:]]


def _clip(value: float, limit: float) -> float:
    return max(-limit, min(limit, value))


def settled_wheel_speeds(
    speeds: Vec3,
    figures: AttitudeFigures,
    *,
    seconds: float,
    dump_above: float,
    dump_until: float,
) -> Vec3:
    """Return the wheels' speeds `seconds` later in a body held still, in closed form.

    The wheels take up the constant disturbance, so each one's momentum grows by the torque times
    the time. Whenever it passes `dump_above` of a wheel's momentum, either way round, it falls
    back to `dump_until`, as a dump would take it: a sawtooth. The dump's own time, under an
    orbit, is left out.
    """
    full = figures.wheel_momentum_nms
    top, bottom = dump_above * full, dump_until * full
    settled = []
    for speed in speeds:
        momentum = speed * figures.wheel_inertia_kg_m2 + figures.disturbance_torque_nm * seconds
        if abs(momentum) > top:
            momentum = math.copysign(bottom + (abs(momentum) - top) % (top - bottom), momentum)
        settled.append(momentum / figures.wheel_inertia_kg_m2)
    return (settled[0], settled[1], settled[2])
