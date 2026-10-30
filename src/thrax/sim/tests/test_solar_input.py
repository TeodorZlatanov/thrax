"""The solar input following the arrays' angle to the Sun, live and through the catch-up."""

import math
from datetime import timedelta

import pytest

from thrax.element_sets.store import ElementSetStore
from thrax.sim.attitude import AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.onboard.adcs import AdcsMode, pointing_error_rad, sun_angle_rad
from thrax.sim.onboard.software import OnboardMode, SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.flight import FIGURES, NOW, ORBIT_S, Flight, pointed
from thrax.sim.tests.onboard import ATTITUDE, onboard_software
from thrax.sim.tests.recorded_orbit import store_recorded_element_set
from thrax.sim.true_position import TruePosition

ARRAY_W = FIGURES.solar_generation_w


def energy_in_over_an_orbit(flight: Flight, *, check_the_cosine: bool) -> float:
    """Fly an orbit and return the solar energy taken in, in Wh, a second's input at a time."""
    energy_wh, sunlit_seconds = 0.0, 0
    for _ in range(ORBIT_S):
        flight.fly(1)
        readings = flight.spacecraft.readings()
        energy_wh += readings.solar_input_w / 3600
        if check_the_cosine and readings.solar_input_w > 0:
            sunlit_seconds += 1
            expected = ARRAY_W * max(0.0, math.cos(sun_angle_rad(readings)))
            assert readings.solar_input_w == pytest.approx(expected, abs=1e-9)
    if check_the_cosine:
        assert sunlit_seconds > 0
    return energy_wh


def test_sun_gives_the_whole_array_in_sunlight(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState(), energy_wh=40.0)

    lowest = ARRAY_W
    for _ in range(ORBIT_S // 60):
        flight.fly(60)
        solar_input = flight.spacecraft.power_readings().solar_input_w
        if solar_input > 0:
            lowest = min(lowest, solar_input)

    assert lowest == pytest.approx(ARRAY_W, rel=0.01)


def test_over_an_orbit_in_nadir_the_input_follows_the_sun_angle_with_half_suns_energy(tmp_path):
    sun = Flight(tmp_path / "sun", pointed(AdcsMode.SUN), SoftwareState(), energy_wh=40.0)
    nadir = Flight(
        tmp_path / "nadir",
        pointed(AdcsMode.NADIR),
        SoftwareState(adcs_mode=AdcsMode.NADIR),
        energy_wh=40.0,
    )

    sun_wh = energy_in_over_an_orbit(sun, check_the_cosine=False)
    nadir_wh = energy_in_over_an_orbit(nadir, check_the_cosine=True)

    # Measured: 37.96 Wh in SUN and 18.76 Wh in NADIR, against the 24.5 Wh an orbit uses.
    assert sun_wh == pytest.approx(37.96, abs=0.05)
    assert nadir_wh == pytest.approx(18.76, abs=0.05)
    assert 0.4 < nadir_wh / sun_wh < 0.6


def caught_up(folder, attitude: AttitudeState, mode: AdcsMode, *, energy_wh: float, seconds: int):
    folder.mkdir()
    store_recorded_element_set(folder)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=energy_wh, at=NOW, frames_sent=0, packets_sent=0, attitude=attitude),
        figures=FIGURES,
        attitude=ATTITUDE,
        true_position=TruePosition(ElementSetStore(folder)),
    )
    software = onboard_software(SoftwareState(adcs_mode=mode))
    catch_up(spacecraft, software, NOW + timedelta(seconds=seconds))
    return spacecraft, software


def test_the_catch_up_drains_a_nadir_orbit_as_one_second_steps_do(tmp_path):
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

    drained_wh = 40.0 - flown.spacecraft.state.energy_wh
    assert drained_wh > 4
    # Measured 0.06 Wh apart. Each minute's step holds the angle of the attitude settled at its
    # end, about 4° on from its start in NADIR, which evens out over the orbit (0.005 Wh). The
    # rest is the wheels' load: the catch-up's closed form fills all three wheels, to 420 rpm in
    # the orbit, while in NADIR the body passes most of the momentum to one.
    assert spacecraft.state.energy_wh == pytest.approx(flown.spacecraft.state.energy_wh, abs=0.1)


def test_a_long_nadir_gap_starts_safe_mode_and_ends_in_sun(tmp_path):
    spacecraft, software = caught_up(
        tmp_path / "state",
        pointed(AdcsMode.NADIR),
        AdcsMode.NADIR,
        energy_wh=30.0,
        seconds=8 * 3600,
    )

    state = software.state
    assert state.mode is OnboardMode.SAFE
    assert state.safe_since is not None and state.safe_since < NOW + timedelta(hours=6)
    assert state.adcs_mode is AdcsMode.SUN
    assert pointing_error_rad(AdcsMode.SUN, spacecraft.readings()) < 1e-6
    # SUN in safe mode charges again.
    assert spacecraft.power_readings().state_of_charge_pct > 20
