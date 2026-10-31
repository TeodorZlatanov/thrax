"""The seized wheel drift note's working (`docs/notes/seized-wheel-drift.md`), from the code.

The closed form is checked against a numerical integration of the same motion first, then
against the flown Simulator, which also has the controller, the field and the other axes in it.
"""

import math
from dataclasses import replace

import pytest

from thrax.sim.attitude import RPM, AttitudeFigures
from thrax.sim.faults import FaultEffects
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.seized_wheel import drift_angle_rad, starting_rate_rad_s, time_to_drift_s
from thrax.sim.tests.flight import Flight, pointed
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = AttitudeFigures.from_model(load_spacecraft_model().attitude)
Y = 1
WARN_DEG = 5.0
"""POINT_ERR's WARN limit."""

WORKED_WHEEL_RPM = 246.5
"""The worked example's wheel Y speed at the seizure, recorded from the flown Simulator: started
at 300 rpm in NADIR, flown a minute, then seized (`flown_seizure`)."""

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

    assert math.degrees(rate) == pytest.approx(0.303, abs=0.001)
    assert t == pytest.approx(16.5, abs=0.1)
    for answer in PAPER_ANSWERS_S:
        assert answer == pytest.approx(t, abs=PAPER_TOLERANCE_S)


def flown_seizure(tmp_path, start_rpm: float) -> tuple[float, int]:
    """Seize wheel Y a minute into NADIR; return its speed then, in rpm, and the seconds to WARN."""
    attitude = pointed(AdcsMode.NADIR)
    wheels = (attitude.wheel_speed_rad_s[0], start_rpm * RPM, attitude.wheel_speed_rad_s[2])
    flight = Flight(
        tmp_path,
        replace(attitude, wheel_speed_rad_s=wheels),
        SoftwareState(adcs_mode=AdcsMode.NADIR),
    )
    # A minute settles the body into NADIR's turn, once an orbit, before the seizure.
    flight.fly(60)
    seized_rpm = flight.spacecraft.state.attitude.wheel_speed_rad_s[Y] / RPM
    flight.spacecraft.take_faults(FaultEffects(seized_wheel=Y))
    seconds = flight.fly_until(
        lambda each: math.degrees(each.pointing_error()) > WARN_DEG, at_most=3600
    )
    return seized_rpm, seconds


def closed_form_s(wheel_rpm: float) -> float:
    rate = starting_rate_rad_s(
        wheel_rpm * RPM, FIGURES.wheel_inertia_kg_m2, FIGURES.inertia_kg_m2[Y]
    )
    return time_to_drift_s(
        math.radians(WARN_DEG), rate, FIGURES.disturbance_torque_nm, FIGURES.inertia_kg_m2[Y]
    )


def test_the_flown_simulator_passes_the_limit_in_the_second_the_closed_form_gives(tmp_path):
    seized_rpm, flown = flown_seizure(tmp_path, 300.0)

    assert seized_rpm == pytest.approx(WORKED_WHEEL_RPM, abs=0.1)
    # The Simulator ticks once a second, so it can only say which second the limit passed in.
    assert flown == math.ceil(closed_form_s(seized_rpm))


def test_from_a_slow_wheel_the_flown_simulator_drifts_later_than_the_closed_form(tmp_path):
    seized_rpm, flown = flown_seizure(tmp_path, 0.0)
    closed = closed_form_s(seized_rpm)

    # Measured 91 s against 80.5 s, from -53.5 rpm: the note says why.
    assert seized_rpm == pytest.approx(-53.5, abs=0.1)
    assert closed < flown < 1.25 * closed
