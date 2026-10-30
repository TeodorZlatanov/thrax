"""The ADCS in a closed loop with the attitude physics, through the Downlink's tick."""

import math
from dataclasses import replace
from datetime import timedelta

import pytest

from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.element_sets.store import ElementSetStore
from thrax.sim.attitude import AttitudeState
from thrax.sim.downlink import Downlink
from thrax.sim.onboard.adcs import AdcsMode, pointing_error_rad, target_axes
from thrax.sim.onboard.software import OnboardSoftware, SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import PowerFigures
from thrax.sim.rotation import axis_angle, from_axes, norm, product, scale, unit
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.onboard import ATTITUDE, TUMBLING, onboard_software
from thrax.sim.tests.recorded_orbit import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    store_recorded_element_set,
)
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
NOW = RECORDED_EPOCH.replace(microsecond=0) + timedelta(hours=1)
ORBIT_S = 5_700
DEGREE = math.radians(1)


class Flight:
    """A spacecraft and its Onboard Software, ticked a second at a time by the Downlink."""

    def __init__(self, folder, attitude: AttitudeState, software: SoftwareState) -> None:
        store_recorded_element_set(folder)
        self.spacecraft = Spacecraft(
            OnboardState(energy_wh=80.0, at=NOW, frames_sent=0, packets_sent=0, attitude=attitude),
            figures=FIGURES,
            attitude=ATTITUDE,
            true_position=TruePosition(ElementSetStore(folder)),
        )
        self.software: OnboardSoftware = onboard_software(software)
        self.downlink = Downlink(self.spacecraft, self.software, lambda _: None)
        self.seconds = 0

    def fly(self, seconds: int) -> None:
        for _ in range(seconds):
            self.seconds += 1
            self.downlink.transmit(NOW + timedelta(seconds=self.seconds))

    def fly_until(self, done, *, at_most: int) -> int:
        """Fly until `done(self)` holds; return the seconds it took."""
        start = self.seconds
        while not done(self):
            assert self.seconds - start < at_most, "didn't happen in time"
            self.fly(1)
        return self.seconds - start

    @property
    def mode(self) -> AdcsMode:
        return self.software.state.adcs_mode

    def rate(self) -> float:
        return norm(self.spacecraft.readings().body_rate_rad_s)

    def pointing_error(self) -> float:
        return pointing_error_rad(self.mode, self.spacecraft.readings())


def pointed(mode: AdcsMode, *, turned_by_deg: float = 0.0) -> AttitudeState:
    """The attitude at NOW settled in `mode`, then turned about its X axis."""
    true = Orbit(RECORDED_ELEMENT_SET).state_at(NOW)
    position = (true.position_km.x, true.position_km.y, true.position_km.z)
    velocity = (true.velocity_km_per_s.x, true.velocity_km_per_s.y, true.velocity_km_per_s.z)
    sun = sun_position(NOW)
    axes = target_axes(mode, unit((sun.x, sun.y, sun.z)), scale(unit(position), -1), unit(velocity))
    assert axes is not None
    turn = axis_angle((1.0, 0.0, 0.0), math.radians(turned_by_deg))
    return AttitudeState(quaternion=product(from_axes(*axes), turn))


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


@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.NADIR])
def test_the_pointing_holds_through_an_orbit_and_its_eclipse(tmp_path, mode):
    flight = Flight(tmp_path, pointed(mode), SoftwareState(adcs_mode=mode))

    worst, eclipsed = 0.0, False
    for _ in range(ORBIT_S // 60):
        flight.fly(60)
        worst = max(worst, flight.pointing_error())
        eclipsed = eclipsed or flight.spacecraft.power_readings().solar_input_w == 0

    assert eclipsed
    assert worst < 0.5 * DEGREE
