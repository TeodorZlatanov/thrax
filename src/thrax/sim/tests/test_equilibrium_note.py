"""The equilibrium temperature note's answers (`docs/notes/equilibrium-temperature.md`)."""

import math

import pytest

from thrax.sim.tests.flight import FIGURES
from thrax.sim.tests.onboard import THERMAL
from thrax.sim.thermal import KELVIN, STEFAN_BOLTZMANN

ARRAY = THERMAL.solar_array
SUN = THERMAL.solar_constant_w_m2
ECLIPSE_MIDDLE_KM = 6880.8
"""BALKAN-2's distance from the Earth's centre at 01:17:57 UTC on 2026-10-28."""
EARTH_RADIUS_KM = 6378.137

PAPER_TOLERANCE_K = 1.0
"""How close the hand-calculated answers must come to the code's."""
PAPER_ANSWERS: list[tuple[str, float]] = []
"""The hand-calculated answers to parts 1, 2 and 3 in °C, as ("sunlit", "working" or "eclipse", °C)."""


def sunlit_c() -> float:
    return (ARRAY.absorptivity * SUN / (2 * ARRAY.emissivity * STEFAN_BOLTZMANN)) ** 0.25 - KELVIN


def working_c() -> float:
    absorbed = ARRAY.absorptivity * SUN - FIGURES.solar_generation_w / ARRAY.area_m2
    return (absorbed / (2 * ARRAY.emissivity * STEFAN_BOLTZMANN)) ** 0.25 - KELVIN


def eclipse_c() -> float:
    view = (EARTH_RADIUS_KM / ECLIPSE_MIDDLE_KM) ** 2
    return (THERMAL.earth_infrared_w_m2 * view / (2 * STEFAN_BOLTZMANN)) ** 0.25 - KELVIN


def time_constant_s(kelvin: float) -> float:
    radiative = 4 * ARRAY.emissivity * STEFAN_BOLTZMANN * 2 * ARRAY.area_m2 * kelvin**3
    return ARRAY.heat_capacity_j_per_k / radiative


def test_the_array_in_sunlight_settles_at_63_5_degrees():
    assert sunlit_c() == pytest.approx(63.5, abs=0.05)


def test_delivering_38_4_w_cools_it_to_36_8_degrees():
    assert working_c() == pytest.approx(36.8, abs=0.05)


def test_in_eclipse_it_would_settle_at_minus_67_3_degrees():
    assert eclipse_c() == pytest.approx(-67.3, abs=0.05)


def test_its_time_constant_is_8_minutes_warm_and_24_cold():
    assert time_constant_s(300) == pytest.approx(472, abs=1)
    assert time_constant_s(eclipse_c() + KELVIN) == pytest.approx(1460, abs=5)
    # The eclipse, 2,124 s, is only about 1.5 time constants at the cold end.
    assert 2124 / time_constant_s(eclipse_c() + KELVIN) == pytest.approx(1.45, abs=0.01)


@pytest.mark.parametrize(("part", "celsius"), PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(part, celsius):
    expected = {"sunlit": sunlit_c(), "working": working_c(), "eclipse": eclipse_c()}[part]

    assert math.isclose(celsius, expected, abs_tol=PAPER_TOLERANCE_K)
