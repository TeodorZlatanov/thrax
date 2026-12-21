"""The equilibrium temperatures of the solar array, as a worked example from the code."""

import math

import pytest

from thrax.pointing.law import ARRAYS_AXIS, IMAGER_AXIS
from thrax.sim.tests.flight import FIGURES
from thrax.sim.tests.onboard import THERMAL
from thrax.sim.thermal import KELVIN, STEFAN_BOLTZMANN, Surroundings, plate_view_factor

ARRAY = THERMAL.solar_array
SUN = THERMAL.solar_constant_w_m2
ECLIPSE_MIDDLE_KM = 6880.8
"""BALKAN-2's distance from the Earth's centre at 01:17:57 UTC on 2026-10-28."""
EARTH_RADIUS_KM = 6378.137

PAPER_TOLERANCE_K = 1.0
"""How close the hand-calculated answers must come to the code's."""
PAPER_ANSWERS: list[tuple[str, float]] = []
"""Independent hand calculations in °C, as ("sunlit", "working", "eclipse" or "nadir", °C)."""
PAPER_VIEW_TOLERANCE = 0.005
PAPER_VIEW_FACTORS: list[float] = []
"""Independent hand calculations of the share of its view the Earth fills for an edge-on face."""


def sunlit_c() -> float:
    return (ARRAY.absorptivity * SUN / (2 * ARRAY.emissivity * STEFAN_BOLTZMANN)) ** 0.25 - KELVIN


def working_c() -> float:
    absorbed = ARRAY.absorptivity * SUN - FIGURES.solar_generation_w / ARRAY.area_m2
    return (absorbed / (2 * ARRAY.emissivity * STEFAN_BOLTZMANN)) ** 0.25 - KELVIN


def eclipse_c() -> float:
    view = (EARTH_RADIUS_KM / ECLIPSE_MIDDLE_KM) ** 2
    return (THERMAL.earth_infrared_w_m2 * view / (2 * STEFAN_BOLTZMANN)) ** 0.25 - KELVIN


def edge_on_view() -> float:
    """The share of an edge-on face's view the Earth fills: half its disc, at a slant."""
    radius = math.asin(EARTH_RADIUS_KM / ECLIPSE_MIDDLE_KM)
    return (radius - math.sin(radius) * math.cos(radius)) / math.pi


def nadir_eclipse_c() -> float:
    """NADIR holds the array edge-on to the Earth, so both faces take its infrared."""
    return (THERMAL.earth_infrared_w_m2 * edge_on_view() / STEFAN_BOLTZMANN) ** 0.25 - KELVIN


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


def test_the_earth_fills_0_267_of_an_edge_on_faces_view():
    in_nadir = Surroundings(
        sun_direction=ARRAYS_AXIS,
        sunlit=False,
        nadir_direction=IMAGER_AXIS,
        earth_ratio=EARTH_RADIUS_KM / ECLIPSE_MIDDLE_KM,
    )

    assert edge_on_view() == pytest.approx(0.267, abs=0.0005)
    assert plate_view_factor(ARRAYS_AXIS, in_nadir) == pytest.approx(edge_on_view(), abs=1e-12)


def test_in_eclipse_in_nadir_it_would_settle_at_minus_90_4_degrees():
    assert nadir_eclipse_c() == pytest.approx(-90.4, abs=0.05)
    # Its time constant there is as long as the whole eclipse.
    assert time_constant_s(nadir_eclipse_c() + KELVIN) == pytest.approx(2086, abs=5)


@pytest.mark.parametrize(("part", "celsius"), PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(part, celsius):
    expected = {
        "sunlit": sunlit_c(),
        "working": working_c(),
        "eclipse": eclipse_c(),
        "nadir": nadir_eclipse_c(),
    }[part]

    assert math.isclose(celsius, expected, abs_tol=PAPER_TOLERANCE_K)


@pytest.mark.parametrize("view_factor", PAPER_VIEW_FACTORS)
def test_the_hand_view_factor_matches_the_code(view_factor):
    assert math.isclose(view_factor, edge_on_view(), abs_tol=PAPER_VIEW_TOLERANCE)
