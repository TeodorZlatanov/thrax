"""The solar input note's answers (`docs/notes/solar-input.md`), from the code."""

import math
from datetime import UTC, datetime, timedelta

import pytest

from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.element_sets.store import ElementSetStore
from thrax.sim.attitude import AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.onboard.adcs import AdcsMode, target_axes
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import NOMINAL
from thrax.sim.rotation import Vec3, from_axes, scale, unit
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

PAPER_TOLERANCE_W = 0.1
"""How close the hand-calculated answer must come to the code's."""
PAPER_ANSWERS: list[float] = []
"""The hand-calculated answers to part 1, the solar input at the NADIR moment, in W."""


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


def test_the_nadir_moment_is_the_cosine_of_the_angle_between_up_and_the_sun(tmp_path):
    up, sun, _ = directions(MOMENT)
    cos_theta = sum(a * b for a, b in zip(up, sun, strict=True))

    assert math.degrees(math.acos(cos_theta)) == pytest.approx(60.48, abs=0.01)
    assert solar_input_at_the_moment(tmp_path) == pytest.approx(38.4 * cos_theta, abs=1e-9)
    assert solar_input_at_the_moment(tmp_path) == pytest.approx(18.92, abs=0.005)


def test_an_orbits_energy_in_nadir_and_in_sun():
    nadir_wh = FIGURES.solar_generation_w * math.cos(BETA) * PERIOD_S / math.pi / 3600
    sun_wh = FIGURES.solar_generation_w * (PERIOD_S - 2120.5) / 3600
    load_wh = FIGURES.load_w(NOMINAL) * PERIOD_S / 3600

    assert nadir_wh == pytest.approx(18.74, abs=0.005)
    assert sun_wh == pytest.approx(37.96, abs=0.005)
    assert load_wh == pytest.approx(24.45, abs=0.005)
    # The note's hand answer: 79.2 Wh to lose at 5.7 Wh an orbit.
    assert 0.8 * 99 / (load_wh - nadir_wh) * PERIOD_S / 3600 == pytest.approx(21.9, abs=0.05)


def test_nadir_from_full_reaches_safe_mode_three_hours_sooner_than_by_hand(tmp_path):
    spacecraft = in_nadir(tmp_path, START, energy_wh=FIGURES.battery_capacity_wh)
    software = onboard_software(SoftwareState(adcs_mode=AdcsMode.NADIR))

    catch_up(spacecraft, software, START + timedelta(hours=24))

    since = software.state.safe_since
    assert since is not None
    # The battery's dip within each orbit brings it 1.4 hours sooner, the Y wheel's load 1.5 more.
    assert (since - START).total_seconds() / 3600 == pytest.approx(19.0, abs=0.05)


@pytest.mark.parametrize("watts", PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(tmp_path, watts):
    assert math.isclose(watts, solar_input_at_the_moment(tmp_path), abs_tol=PAPER_TOLERANCE_W)
