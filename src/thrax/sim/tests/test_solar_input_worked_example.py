"""The solar input to the arrays, as a worked example from the code."""

import math
from datetime import UTC, datetime, timedelta

import pytest

from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.element_sets.store import ElementSetStore
from thrax.pointing.law import AdcsMode, target_axes
from thrax.pointing.rotation import Vec3, from_axes, scale, unit
from thrax.sim.attitude import AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import NOMINAL
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.flight import FIGURES
from thrax.sim.tests.onboard import ATTITUDE, THERMAL, onboard_software
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET, store_recorded_element_set
from thrax.sim.true_position import TruePosition

ORBIT = Orbit(RECORDED_ELEMENT_SET)
MOMENT = datetime(2026, 10, 28, 0, 15, tzinfo=UTC)
START = datetime(2026, 10, 28, tzinfo=UTC)
PERIOD_S = 5679.5
BETA = math.radians(13.65)
"""The Sun's angle from the orbit's plane."""
ECLIPSE_S = 2120.5

PAPER_TOLERANCE_W = 0.1
"""How close the hand-calculated answer must come to the code's."""
PAPER_ANSWERS: list[float] = []
"""Independent hand calculations of the solar input at the NADIR moment, in W."""


def directions(utc: datetime) -> tuple[Vec3, Vec3, Vec3]:
    """The position's, the Sun's and the velocity's directions in TEME at `utc`."""
    state = ORBIT.state_at(utc)
    sun = sun_position(utc)
    position, velocity = state.position_km, state.velocity_km_per_s
    return (
        unit((position.x, position.y, position.z)),
        unit((sun.x, sun.y, sun.z)),
        unit((velocity.x, velocity.y, velocity.z)),
    )


def in_nadir(folder, utc: datetime, *, energy_wh: float) -> Spacecraft:
    """A spacecraft settled in NADIR at `utc`, on the recorded orbit."""
    store_recorded_element_set(folder)
    up, sun, velocity = directions(utc)
    axes = target_axes(AdcsMode.NADIR, sun, scale(up, -1), velocity)
    assert axes is not None
    return Spacecraft(
        OnboardState(
            energy_wh=energy_wh,
            at=utc,
            frames_sent=0,
            packets_sent=0,
            attitude=AttitudeState(quaternion=from_axes(*axes)),
        ),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(folder)),
    )


def solar_input_at_the_moment(folder) -> float:
    return in_nadir(folder, MOMENT, energy_wh=50.0).power_readings().solar_input_w


def test_the_nadir_moment_is_the_sine_of_the_angle_between_up_and_the_sun(tmp_path):
    up, sun, _ = directions(MOMENT)
    from_up = math.acos(sum(a * b for a, b in zip(up, sun, strict=True)))

    assert math.degrees(from_up) == pytest.approx(60.48, abs=0.01)
    assert solar_input_at_the_moment(tmp_path) == pytest.approx(38.4 * math.sin(from_up), abs=1e-9)
    assert solar_input_at_the_moment(tmp_path) == pytest.approx(33.41, abs=0.005)


def test_an_orbits_energy_in_nadir_and_in_sun():
    # With the Sun in the orbit's plane the arrays give the sine of the angle round from noon,
    # until the eclipse begins half its own angle short of midnight.
    eclipse_half = math.pi * ECLIPSE_S / PERIOD_S
    nadir_wh = FIGURES.solar_generation_w * (1 + math.cos(eclipse_half)) * PERIOD_S / math.pi / 3600
    sun_wh = FIGURES.solar_generation_w * (PERIOD_S - ECLIPSE_S) / 3600
    load_wh = FIGURES.load_w(NOMINAL) * PERIOD_S / 3600

    assert nadir_wh == pytest.approx(26.75, abs=0.005)
    assert sun_wh == pytest.approx(37.96, abs=0.005)
    assert load_wh == pytest.approx(24.45, abs=0.005)


def test_an_orbits_energy_in_nadir_at_the_suns_true_angle():
    # The Sun is 13.65° off the plane, so at noon the arrays still see sin 13.65° of it.
    steps = 5680
    sunlit = [
        math.sqrt(1 - (math.cos(BETA) * math.cos(round_from_noon)) ** 2)
        for round_from_noon in (2 * math.pi * step / steps - math.pi for step in range(steps))
        if abs(round_from_noon) < math.pi * (1 - ECLIPSE_S / PERIOD_S)
    ]
    exact_wh = FIGURES.solar_generation_w * sum(sunlit) / steps * PERIOD_S / 3600

    assert exact_wh == pytest.approx(28.03, abs=0.05)


def test_a_day_in_nadir_from_full_keeps_the_battery_above_80_percent(tmp_path):
    spacecraft = in_nadir(tmp_path, START, energy_wh=FIGURES.battery_capacity_wh)
    software = onboard_software(SoftwareState(adcs_mode=AdcsMode.NADIR))

    catch_up(spacecraft, software, START + timedelta(hours=24))

    lowest = min(sample.sample.state_of_charge_pct for sample in software.state.store)
    assert software.state.safe_since is None
    assert lowest > 80


@pytest.mark.parametrize("watts", PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(tmp_path, watts):
    assert math.isclose(watts, solar_input_at_the_moment(tmp_path), abs_tol=PAPER_TOLERANCE_W)
