"""The ADCS in a closed loop with the attitude physics, through the Downlink's tick."""

import math
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from thrax.astro.frames import geodetic_position, teme_to_earth_fixed
from thrax.astro.propagation import Orbit
from thrax.pointing.law import AdcsMode
from thrax.pointing.rotation import angle_between, norm, subtract
from thrax.sim.attitude import AttitudeState, tumbling
from thrax.sim.onboard.adcs import commanded_rate_rad_s
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard.target import GroundTarget
from thrax.sim.tests.flight import NOW, ORBIT_S, Flight, pointed
from thrax.sim.tests.onboard import ATTITUDE, TUMBLING
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET

DEGREE = math.radians(1)


def test_detumble_brings_5_deg_per_s_to_rest_within_two_orbits_and_hands_over_to_sun(tmp_path):
    flight = Flight(tmp_path, TUMBLING, SoftwareState(adcs_mode=AdcsMode.DETUMBLE))

    took = flight.fly_until(lambda f: f.mode is AdcsMode.SUN, at_most=2 * ORBIT_S)

    assert flight.rate() < math.radians(0.5)
    assert took > 600
    # Then SUN points the arrays at the Sun.
    flight.fly(300)
    assert flight.pointing_error() < DEGREE


@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.NADIR])
def test_a_90_degree_slew_settles_within_5_minutes_below_a_degree(tmp_path, mode):
    flight = Flight(tmp_path, pointed(mode, turned_by_deg=90), SoftwareState(adcs_mode=mode))
    flight.fly(1)
    assert flight.pointing_error() > math.radians(80)

    flight.fly(299)

    assert flight.pointing_error() < DEGREE
    assert flight.mode is mode


def test_a_half_turn_slew_never_turns_fast_enough_to_call_detumble(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN, turned_by_deg=179), SoftwareState())

    fastest = 0.0
    for _ in range(400):
        flight.fly(1)
        fastest = max(fastest, flight.rate())

    assert flight.mode is AdcsMode.SUN
    assert fastest < math.radians(1.1)
    assert flight.pointing_error() < DEGREE


@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.NADIR])
def test_above_3_deg_per_s_the_adcs_enters_detumble_from_any_mode(tmp_path, mode):
    spinning = replace(pointed(mode), body_rate_rad_s=(0.0, 0.0, math.radians(3.5)))
    flight = Flight(tmp_path, spinning, SoftwareState(adcs_mode=mode))

    flight.fly(1)

    assert flight.mode is AdcsMode.DETUMBLE


def place_ahead(at: datetime) -> GroundTarget:
    """A place 2° east of where BALKAN-2-SIM will be 4.5 minutes after `at`."""
    then = at + timedelta(seconds=270)
    position = Orbit(RECORDED_ELEMENT_SET).state_at(then).position_km
    ground = geodetic_position(teme_to_earth_fixed(position, then))
    return GroundTarget(ground.latitude_deg, ground.longitude_deg + 2)


def as_left_by(mode: AdcsMode, at: datetime, place: GroundTarget) -> AttitudeState:
    """The attitude `mode` leaves at `at`: settled, or for DETUMBLE turning at 2.5 °/s."""
    if mode is AdcsMode.DETUMBLE:
        rate = tumbling(math.radians(2.5)).body_rate_rad_s
        return replace(pointed(AdcsMode.SUN, at=at), body_rate_rad_s=rate)
    return pointed(mode, at=at, target=place if mode is AdcsMode.TARGET else None)


@pytest.mark.parametrize("quarter", range(4))
@pytest.mark.parametrize(
    ("before", "after"),
    [
        (before, after)
        for before in AdcsMode
        for after in (AdcsMode.SUN, AdcsMode.NADIR, AdcsMode.TARGET)
        if before is not after
    ],
)
def test_from_any_mode_to_any_other_the_pointing_settles_within_5_minutes(
    tmp_path, before, after, quarter
):
    at = NOW + timedelta(seconds=quarter * ORBIT_S / 4)
    place = place_ahead(at)
    flight = Flight(
        tmp_path,
        as_left_by(before, at, place),
        SoftwareState(adcs_mode=after, target=place),
        start=at,
    )

    # Measured: at most 232 s, for a turn of 153°.
    flight.fly(270)
    worst = 0.0
    for _ in range(30):
        flight.fly(1)
        worst = max(worst, flight.pointing_error())

    assert flight.mode is after
    assert worst < DEGREE


def rate_error(flight: Flight) -> float:
    readings = flight.spacecraft.readings()
    commanded = commanded_rate_rad_s(flight.mode, readings)
    return norm(subtract(readings.body_rate_rad_s, commanded))


def from_the_vertical_deg(flight: Flight) -> float:
    """How far the Sun is from straight up at noon, or from straight down at midnight."""
    readings = flight.spacecraft.readings()
    assert readings.nadir_direction is not None
    from_down = math.degrees(angle_between(readings.nadir_direction, readings.sun_direction))
    return min(from_down, 180 - from_down)


def test_over_an_orbit_nadir_holds_the_imager_down_and_the_arrays_as_near_the_sun_as_they_go(
    tmp_path,
):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.NADIR))
    # A minute settles the body into NADIR's turn, from rest.
    flight.fly(60)

    off_nadir, off_sun, off_rate = 0.0, 0.0, 0.0
    for _ in range(ORBIT_S):
        flight.fly(1)
        off_nadir = max(off_nadir, flight.pointing_error())
        off_sun = max(off_sun, flight.turning_error())
        off_rate = max(off_rate, rate_error(flight))

    assert off_nadir < DEGREE
    assert off_sun < DEGREE
    # Measured: 0.007 °/s with the Sun 13.7° off the orbit's plane, so noon is no worse a time.
    assert off_rate < 0.05 * DEGREE


SUN_IN_THE_ORBITS_PLANE = RECORDED_ELEMENT_SET | {"RA_OF_ASC_NODE": 34.0}
SUN_A_DEGREE_OFF_IT = RECORDED_ELEMENT_SET | {"RA_OF_ASC_NODE": 211.6}


@pytest.mark.parametrize("elements", [SUN_IN_THE_ORBITS_PLANE, SUN_A_DEGREE_OFF_IT])
def test_as_the_sun_passes_overhead_nadir_lags_and_catches_up_but_keeps_the_imager_down(
    tmp_path, elements
):
    flight = Flight(
        tmp_path,
        pointed(AdcsMode.NADIR, elements=elements),
        SoftwareState(adcs_mode=AdcsMode.NADIR),
        elements=elements,
    )

    flight.fly(60)

    off_nadir, fastest, lagging, blurring = 0.0, 0.0, 0, []
    for _ in range(ORBIT_S):
        flight.fly(1)
        off_nadir = max(off_nadir, flight.pointing_error())
        fastest = max(fastest, flight.rate())
        lagging += flight.turning_error() > 5 * DEGREE
        if rate_error(flight) > 0.05 * DEGREE:
            blurring.append(from_the_vertical_deg(flight))

    assert flight.mode is AdcsMode.NADIR
    # Measured: 0.97° with the Sun in the plane, 0.72° with it a degree off.
    assert off_nadir < DEGREE
    # Measured: 1.01 °/s and 1.96 °/s, below the 3 °/s that calls DETUMBLE.
    assert fastest < 2.1 * DEGREE
    # Measured: 386 s and 189 s of the orbit, at noon and again at midnight.
    assert 0 < lagging < 420
    # Measured: 467 s and 298 s, about four minutes around noon and four around midnight at most.
    assert 0 < len(blurring) < 500
    assert max(blurring) < 20
    assert flight.turning_error() < DEGREE


def test_the_sun_pointing_holds_through_an_orbit_and_its_eclipse(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState())

    worst, eclipsed = 0.0, False
    for _ in range(ORBIT_S // 60):
        flight.fly(60)
        worst = max(worst, flight.pointing_error())
        eclipsed = eclipsed or flight.spacecraft.power_readings().solar_input_w == 0

    assert eclipsed
    assert worst < 0.5 * DEGREE


@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.NADIR])
def test_wheels_past_80_percent_are_dumped_below_20_while_the_pointing_holds(tmp_path, mode):
    top = ATTITUDE.wheel_top_speed_rad_s
    full = replace(pointed(mode), wheel_speed_rad_s=(0.85 * top, -0.5 * top, 0.3 * top))
    flight = Flight(tmp_path, full, SoftwareState(adcs_mode=mode))

    flight.fly(1)
    assert flight.software.state.momentum_dumping
    worst = 0.0
    while flight.software.state.momentum_dumping:
        assert flight.seconds < ORBIT_S, "the dump took more than an orbit"
        flight.fly(10)
        worst = max(worst, flight.pointing_error())

    wheels = flight.spacecraft.readings().wheel_speed_rad_s
    assert max(abs(speed) for speed in wheels) < 0.2 * top
    # Measured: 0.05° in SUN and 0.52° in NADIR, well inside the 5° WARN.
    assert worst < DEGREE


def test_the_disturbance_fills_the_wheels_while_pointing(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState())

    flight.fly(3600)

    wheels = flight.spacecraft.readings().wheel_speed_rad_s
    momentum = [speed * ATTITUDE.wheel_inertia_kg_m2 for speed in wheels]
    # The wheels take up the body-fixed disturbance: 2e-7 N·m for an hour on each axis.
    assert momentum == pytest.approx([7.2e-4] * 3, rel=0.05)
    assert not flight.software.state.momentum_dumping


def test_detumble_never_dumps(tmp_path):
    top = ATTITUDE.wheel_top_speed_rad_s
    full = replace(TUMBLING, wheel_speed_rad_s=(0.9 * top, 0.0, 0.0))
    flight = Flight(tmp_path, full, SoftwareState(adcs_mode=AdcsMode.DETUMBLE))

    flight.fly(60)

    assert flight.mode is AdcsMode.DETUMBLE
    assert not flight.software.state.momentum_dumping
