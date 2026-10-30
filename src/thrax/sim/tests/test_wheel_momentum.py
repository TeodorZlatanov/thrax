"""The wheel momentum note's answers (`docs/notes/wheel-momentum.md`), from the code's figures."""

import math

import pytest

from thrax.sim.attitude import RPM, AttitudeFigures, settled_wheel_speeds
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = AttitudeFigures.from_model(load_spacecraft_model().attitude)
HOUR_S = 3600

PAPER_TOLERANCE_H = 0.1
"""How close the hand-calculated answers must come to the code's."""
PAPER_ANSWERS: list[tuple[str, float]] = []
"""The hand-calculated answers to parts 3 and 4, in hours, as ("fill" or "period", hours)."""


def time_to_fill_h(from_share: float, to_share: float) -> float:
    """Hours for the disturbance to take one wheel from one share of its momentum to another."""
    gained = (to_share - from_share) * FIGURES.wheel_momentum_nms
    return gained / FIGURES.disturbance_torque_nm / HOUR_S


def test_the_wheels_inertia_and_the_dump_thresholds():
    assert FIGURES.wheel_inertia_kg_m2 == pytest.approx(2.578e-5, rel=1e-3)
    assert 0.8 * FIGURES.wheel_top_speed_rad_s / RPM == pytest.approx(4800)
    assert 0.2 * FIGURES.wheel_top_speed_rad_s / RPM == pytest.approx(1200)


def test_the_disturbance_fills_a_wheel_to_80_percent_in_18_hours():
    assert time_to_fill_h(0.0, 0.8) == pytest.approx(18.0)


def test_the_sawtooths_period_is_13_and_a_half_hours():
    assert time_to_fill_h(0.2, 0.8) == pytest.approx(13.5)


def test_six_hours_after_a_dump_a_wheel_reads_2800_rpm():
    start = 1200 * RPM

    speeds = settled_wheel_speeds(
        (start, start, start),
        FIGURES,
        seconds=6 * HOUR_S,
        dump_above=0.8,
        dump_until=0.2,
    )

    assert [speed / RPM for speed in speeds] == pytest.approx([2800] * 3)


def test_the_closed_form_dumps_every_13_and_a_half_hours():
    start = 1200 * RPM
    just_before, just_after = 13.5 * HOUR_S - 60, 13.5 * HOUR_S + 60

    def rpm_after(seconds: float) -> float:
        return (
            settled_wheel_speeds(
                (start, start, start), FIGURES, seconds=seconds, dump_above=0.8, dump_until=0.2
            )[0]
            / RPM
        )

    # A minute is 4.4 rpm of the disturbance either side of the dump.
    assert rpm_after(just_before) == pytest.approx(4795.6, abs=0.1)
    assert rpm_after(just_after) == pytest.approx(1204.4, abs=0.1)
    assert rpm_after(2 * 13.5 * HOUR_S + 60) == pytest.approx(1204.4, abs=0.1)


@pytest.mark.parametrize(("part", "hours"), PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(part, hours):
    expected = {"fill": time_to_fill_h(0.0, 0.8), "period": time_to_fill_h(0.2, 0.8)}[part]

    assert math.isclose(hours, expected, abs_tol=PAPER_TOLERANCE_H)
