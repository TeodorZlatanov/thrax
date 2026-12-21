"""The solar input following the arrays' angle to the Sun, live and through the catch-up."""

import math
from datetime import timedelta

import pytest

from thrax.element_sets.store import ElementSetStore
from thrax.pointing.law import AdcsMode
from thrax.pointing.rotation import angle_between
from thrax.sim.attitude import AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.faults import FaultEffects
from thrax.sim.onboard.adcs import pointing_error_rad, sun_angle_rad
from thrax.sim.onboard.software import OnboardMode, SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.flight import FIGURES, NOW, ORBIT_S, Flight, pointed
from thrax.sim.tests.onboard import ATTITUDE, THERMAL, onboard_software
from thrax.sim.tests.recorded_orbit import store_recorded_element_set
from thrax.sim.true_position import TruePosition

ARRAY_W = FIGURES.solar_generation_w


def test_sun_gives_the_whole_array_in_sunlight(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState(), energy_wh=40.0)

    energy_wh, lowest = 0.0, ARRAY_W
    for _ in range(ORBIT_S):
        flight.fly(1)
        solar_input = flight.spacecraft.power_readings().solar_input_w
        energy_wh += solar_input / 3600
        if solar_input > 0:
            lowest = min(lowest, solar_input)

    assert lowest == pytest.approx(ARRAY_W, rel=0.01)
    # Measured: 37.96 Wh, against the 24.5 Wh an orbit uses.
    assert energy_wh == pytest.approx(37.96, abs=0.05)


def test_in_nadir_the_input_is_lowest_at_noon_and_highest_near_the_day_and_night_line(tmp_path):
    flight = Flight(
        tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.NADIR), energy_wh=40.0
    )

    energy_wh, by_sun_height = 0.0, []
    for _ in range(ORBIT_S):
        flight.fly(1)
        readings = flight.spacecraft.readings()
        energy_wh += readings.solar_input_w / 3600
        if readings.solar_input_w > 0:
            assert readings.solar_input_w == pytest.approx(
                ARRAY_W * math.cos(sun_angle_rad(readings)), abs=1e-9
            )
            assert readings.nadir_direction is not None
            from_up = math.pi - angle_between(readings.nadir_direction, readings.sun_direction)
            by_sun_height.append((math.degrees(from_up), readings.solar_input_w))

    # At noon the Sun is 13.7° from straight up, and the arrays give 38.4 W x sin 13.7°.
    assert min(by_sun_height) == pytest.approx((13.7, 9.1), abs=0.2)
    assert min(watts for _, watts in by_sun_height) == pytest.approx(9.1, abs=0.2)
    on_the_line = [watts for from_up, watts in by_sun_height if 80 < from_up < 100]
    assert min(on_the_line) > 0.98 * ARRAY_W
    # Measured: 28.03 Wh, three quarters of SUN's.
    assert energy_wh == pytest.approx(28.03, abs=0.05)


def caught_up(
    folder,
    attitude: AttitudeState,
    mode: AdcsMode,
    *,
    energy_wh: float,
    seconds: int,
    faults: FaultEffects | None = None,
):
    folder.mkdir()
    store_recorded_element_set(folder)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=energy_wh, at=NOW, frames_sent=0, packets_sent=0, attitude=attitude),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(folder)),
    )
    if faults is not None:
        spacecraft.take_faults(faults)
    software = onboard_software(SoftwareState(adcs_mode=mode))
    catch_up(spacecraft, software, NOW + timedelta(seconds=seconds))
    return spacecraft, software


def test_the_catch_up_charges_through_a_nadir_orbit_as_one_second_steps_do(tmp_path):
    flown = Flight(
        tmp_path / "flown",
        pointed(AdcsMode.NADIR),
        SoftwareState(adcs_mode=AdcsMode.NADIR),
        energy_wh=40.0,
    )
    flown.fly(ORBIT_S)

    spacecraft, _ = caught_up(
        tmp_path / "caught-up",
        pointed(AdcsMode.NADIR),
        AdcsMode.NADIR,
        energy_wh=40.0,
        seconds=ORBIT_S,
    )

    assert flown.spacecraft.state.energy_wh > 43
    # Measured 0.001 Wh apart.
    assert spacecraft.state.energy_wh == pytest.approx(flown.spacecraft.state.energy_wh, abs=0.03)


def test_a_day_in_nadir_from_85_percent_never_calls_safe_mode(tmp_path):
    _, software = caught_up(
        tmp_path / "state",
        pointed(AdcsMode.NADIR),
        AdcsMode.NADIR,
        energy_wh=0.85 * FIGURES.battery_capacity_wh,
        seconds=24 * 3600,
    )

    assert software.state.mode is OnboardMode.NOMINAL
    lowest = min(sample.sample.state_of_charge_pct for sample in software.state.store)
    assert lowest > 80


def test_a_nadir_gap_that_drains_the_battery_starts_safe_mode_and_ends_in_sun(tmp_path):
    spacecraft, software = caught_up(
        tmp_path / "state",
        pointed(AdcsMode.NADIR),
        AdcsMode.NADIR,
        energy_wh=30.0,
        seconds=8 * 3600,
        # With a third of the array gone, NADIR takes in less than an orbit uses.
        faults=FaultEffects(output_scale=2 / 3),
    )

    state = software.state
    assert state.mode is OnboardMode.SAFE
    assert state.safe_since is not None and state.safe_since < NOW + timedelta(hours=6)
    assert state.adcs_mode is AdcsMode.SUN
    assert pointing_error_rad(AdcsMode.SUN, spacecraft.readings()) < 1e-6
    # SUN in safe mode charges again.
    assert spacecraft.power_readings().state_of_charge_pct > 20
