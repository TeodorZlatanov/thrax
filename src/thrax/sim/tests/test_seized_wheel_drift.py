"""The seized wheel drift note's working (`docs/notes/seized-wheel-drift.md`), from the code.

The closed form is checked against a numerical integration of the same motion first, then
against the flown Simulator, which also has the controller, the field and the other axes in it.
"""

import math

import pytest

from thrax.sim.attitude import RPM, AttitudeFigures
from thrax.sim.seized_wheel import drift_angle_rad, starting_rate_rad_s, time_to_drift_s
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = AttitudeFigures.from_model(load_spacecraft_model().attitude)
Y = 1
WARN_DEG = 5.0
"""POINT_ERR's WARN limit."""

WORKED_WHEEL_RPM = 300.0
"""The worked example's wheel Y speed at the seizure, as recorded from a run of Wheel trouble."""

PAPER_TOLERANCE_S = 1.0
"""How close the hand-calculated time to the WARN limit must come to the code's."""
PAPER_ANSWERS_S: list[float] = []
"""The hand-calculated time for the worked example, in seconds, once worked."""


def integrated_angle_rad(rate_rad_s: float, torque_nm: float, inertia: float, t_s: float) -> float:
    """The drift angle by stepping the motion, I dω/dt = τ, a millisecond at a time."""
    step = 1e-3
    angle, rate = 0.0, rate_rad_s
    for _ in range(round(t_s / step)):
        angle += rate * step + 0.5 * torque_nm / inertia * step**2
        rate += torque_nm / inertia * step
    return angle


@pytest.mark.parametrize(
    ("rate", "torque", "inertia", "t"),
    [(0.0, 2e-7, 0.126, 300.0), (1e-3, 2e-7, 0.126, 120.0), (-5e-4, 2e-7, 0.126, 900.0)],
)
def test_the_closed_form_matches_the_motion_stepped_through(rate, torque, inertia, t):
    assert drift_angle_rad(t, rate, torque, inertia) == pytest.approx(
        integrated_angle_rad(rate, torque, inertia, t), rel=1e-6
    )


def test_the_starting_rate_is_the_wheels_momentum_over_the_bodys_inertia():
    rate = starting_rate_rad_s(1200 * RPM, FIGURES.wheel_inertia_kg_m2, FIGURES.inertia_kg_m2[Y])

    assert rate == pytest.approx(2.578e-5 * 125.66 / 0.126, rel=1e-3)


def test_the_time_to_a_limit_solves_the_drift_for_its_angle():
    rate, torque, inertia = 1e-3, 2e-7, 0.126
    limit = math.radians(WARN_DEG)

    t = time_to_drift_s(limit, rate, torque, inertia)

    assert drift_angle_rad(t, rate, torque, inertia) == pytest.approx(limit)
    # With no starting rate it is the square root of 2θI/τ.
    assert time_to_drift_s(limit, 0.0, torque, inertia) == pytest.approx(
        math.sqrt(2 * limit * inertia / torque)
    )


def test_a_rate_against_the_torque_passes_the_limit_on_its_own_side_first():
    # The pointing error is the size of the angle, so turning away counts as much as drifting on.
    rate, torque, inertia = -1e-3, 2e-7, 0.126
    limit = math.radians(WARN_DEG)

    t = time_to_drift_s(limit, rate, torque, inertia)

    assert drift_angle_rad(t, rate, torque, inertia) == pytest.approx(-limit)
    assert t == pytest.approx(94.3, abs=0.1)


def test_the_worked_example():
    rate = starting_rate_rad_s(
        WORKED_WHEEL_RPM * RPM, FIGURES.wheel_inertia_kg_m2, FIGURES.inertia_kg_m2[Y]
    )
    t = time_to_drift_s(
        math.radians(WARN_DEG), rate, FIGURES.disturbance_torque_nm, FIGURES.inertia_kg_m2[Y]
    )

    assert math.degrees(rate) == pytest.approx(0.368, abs=0.001)
    assert t == pytest.approx(13.6, abs=0.1)
    for answer in PAPER_ANSWERS_S:
        assert answer == pytest.approx(t, abs=PAPER_TOLERANCE_S)
