"""The attitude physics, propagated directly: what a rigid body with wheels must conserve."""

import math

import pytest

from thrax.pointing.rotation import angle_between, norm, to_inertial
from thrax.sim.attitude import (
    Actuators,
    AttitudeFigures,
    AttitudeState,
    body_momentum,
    magnetic_torque,
    propagate,
    tumbling,
)
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = AttitudeFigures.from_model(load_spacecraft_model().attitude)
ORBIT_S = 5_700
FIELD_T = (2e-5, -1e-5, 3e-5)


def inertial_momentum(state: AttitudeState):
    return to_inertial(state.quaternion, body_momentum(state, FIGURES))


def kinetic_energy(state: AttitudeState) -> float:
    inertia = FIGURES.inertia_kg_m2
    body = sum(i * w**2 for i, w in zip(inertia, state.body_rate_rad_s, strict=True)) / 2
    wheels = sum(FIGURES.wheel_inertia_kg_m2 * w**2 for w in state.wheel_speed_rad_s) / 2
    return body + wheels


def test_the_figures_give_the_wheel_inertia_from_its_momentum_and_speed():
    assert FIGURES.wheel_inertia_kg_m2 == pytest.approx(2.58e-5, rel=1e-3)
    assert FIGURES.wheel_momentum_nms == pytest.approx(0.0162)


def test_with_no_torques_momentum_and_energy_are_kept_over_an_orbit():
    start = AttitudeState(
        body_rate_rad_s=tumbling(math.radians(5)).body_rate_rad_s,
        wheel_speed_rad_s=(100.0, -50.0, 20.0),
    )

    end = propagate(
        start, FIGURES, Actuators(), field_t=FIELD_T, seconds=ORBIT_S, disturbance=False
    )

    before, after = inertial_momentum(start), inertial_momentum(end)
    assert norm(tuple(a - b for a, b in zip(after, before, strict=True))) < 1e-9 * norm(before)
    assert kinetic_energy(end) == pytest.approx(kinetic_energy(start), rel=1e-9)
    assert norm(end.quaternion[1:]) ** 2 + end.quaternion[0] ** 2 == pytest.approx(1, abs=1e-12)


@pytest.mark.parametrize("axis", [0, 1, 2])
def test_a_spin_about_a_principal_axis_stays_about_it(axis):
    rate = [0.0, 0.0, 0.0]
    rate[axis] = math.radians(5)
    start = AttitudeState(body_rate_rad_s=(rate[0], rate[1], rate[2]))

    end = propagate(
        start, FIGURES, Actuators(), field_t=FIELD_T, seconds=ORBIT_S, disturbance=False
    )

    assert angle_between(end.body_rate_rad_s, start.body_rate_rad_s) < 1e-6


def test_a_wheel_torque_moves_momentum_between_wheel_and_body_and_keeps_the_total():
    start = AttitudeState()

    end = propagate(
        start,
        FIGURES,
        Actuators(wheel_torque_nm=(0.0, 0.0, 0.001)),
        field_t=FIELD_T,
        seconds=10,
        disturbance=False,
    )

    wheel = FIGURES.wheel_inertia_kg_m2 * end.wheel_speed_rad_s[2]
    body = FIGURES.inertia_kg_m2[2] * end.body_rate_rad_s[2]
    assert wheel == pytest.approx(0.01)
    assert body == pytest.approx(-0.01)
    assert norm(inertial_momentum(end)) < 1e-12


def test_a_wheel_torque_is_clipped_to_the_motors_limit():
    end = propagate(
        AttitudeState(),
        FIGURES,
        Actuators(wheel_torque_nm=(0.5, 0.0, 0.0)),
        field_t=FIELD_T,
        seconds=1,
        disturbance=False,
    )

    assert FIGURES.wheel_inertia_kg_m2 * end.wheel_speed_rad_s[0] == pytest.approx(0.001)


def test_a_wheel_at_its_top_speed_takes_no_more_torque_that_way():
    top = FIGURES.wheel_top_speed_rad_s
    start = AttitudeState(wheel_speed_rad_s=(top, 0.0, 0.0))

    end = propagate(
        start,
        FIGURES,
        Actuators(wheel_torque_nm=(0.001, 0.0, 0.0)),
        field_t=FIELD_T,
        seconds=1,
        disturbance=False,
    )

    assert end.wheel_speed_rad_s[0] == pytest.approx(top)
    assert end.body_rate_rad_s == pytest.approx((0.0, 0.0, 0.0))


def test_a_dipole_in_a_field_gives_the_torque_m_cross_b():
    assert magnetic_torque((0.2, 0.0, 0.0), (0.0, 3e-5, 0.0)) == pytest.approx((0.0, 0.0, 6e-6))
    assert magnetic_torque((0.0, 0.0, 0.1), (2e-5, 0.0, 0.0)) == pytest.approx((0.0, 2e-6, 0.0))


def test_a_dipole_turns_the_body_by_its_torque_and_is_clipped():
    end = propagate(
        AttitudeState(),
        FIGURES,
        Actuators(dipole_am2=(1.0, 0.0, 0.0)),
        field_t=(0.0, 3e-5, 0.0),
        seconds=10,
        disturbance=False,
    )

    # Clipped to 0.2 A·m², 6 µN·m about +Z for 10 s, while the body barely turns.
    assert FIGURES.inertia_kg_m2[2] * end.body_rate_rad_s[2] == pytest.approx(6e-5, rel=1e-3)


def test_the_disturbance_adds_its_torque_about_each_axis():
    end = propagate(AttitudeState(), FIGURES, Actuators(), field_t=FIELD_T, seconds=10)

    assert body_momentum(end, FIGURES) == pytest.approx((2e-6, 2e-6, 2e-6), rel=1e-3)
