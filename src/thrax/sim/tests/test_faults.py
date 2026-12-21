"""Faults in the physics: each shows only through what the physics reports."""

import math
from datetime import timedelta
from typing import Literal

import pytest

from thrax.pointing.law import AdcsMode
from thrax.sim.faults import (
    ArrayStringLost,
    BatteryCellDegraded,
    FaultEffects,
    HeaterStuck,
    ScheduledFault,
    in_force,
)
from thrax.sim.housekeeping import HeaterMode
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.tests.flight import NOW, Flight, pointed
from thrax.sim.tests.onboard import COLD
from thrax.sim.tests.recorded_adcs import ADCS_MODE_SUN

X = 0


def stuck(state: Literal["ON", "OFF"]) -> FaultEffects:
    return in_force([ScheduledFault(id=1, fault=HeaterStuck(state=state), onset=NOW)], NOW)


def test_a_heater_stuck_on_draws_and_warms_while_the_software_says_it_is_off(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState(heater_mode=HeaterMode.OFF))
    clear = Flight(
        tmp_path / "clear", pointed(AdcsMode.SUN), SoftwareState(heater_mode=HeaterMode.OFF)
    )
    flight.spacecraft.take_faults(stuck("ON"))

    flight.fly(600)
    clear.fly(600)

    assert not flight.software.heater_on
    assert flight.spacecraft.power_readings().heater_load_w == pytest.approx(1.0)
    assert clear.spacecraft.power_readings().heater_load_w == 0.0
    assert (
        flight.spacecraft.readings().battery_temperature_c
        > clear.spacecraft.readings().battery_temperature_c
    )


def test_a_heater_stuck_off_stays_cold_while_the_thermostat_switches_it_on(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState(), temperatures=COLD)
    flight.spacecraft.take_faults(stuck("OFF"))

    flight.fly(5)

    assert flight.software.heater_on
    assert flight.spacecraft.power_readings().heater_load_w == 0.0


def test_clearing_a_stuck_heater_gives_the_switch_back_to_the_software(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState(), temperatures=COLD)
    flight.spacecraft.take_faults(stuck("OFF"))
    flight.fly(5)
    flight.spacecraft.take_faults(FaultEffects())
    flight.fly(1)

    assert flight.spacecraft.power_readings().heater_load_w == pytest.approx(1.0)


def test_faults_in_force_follow_their_onsets_and_clearings_and_a_later_one_replaces():
    later = NOW + timedelta(minutes=10)
    faults = [
        ScheduledFault(id=1, fault=HeaterStuck(state="OFF"), onset=NOW),
        ScheduledFault(id=2, fault=HeaterStuck(state="ON"), onset=later),
        ScheduledFault(
            id=3,
            fault=BatteryCellDegraded(),
            onset=NOW,
            cleared_at=later,
        ),
        ScheduledFault(id=4, fault=ArrayStringLost(output_lost=0.5), onset=later),
    ]

    assert in_force(faults, NOW - timedelta(seconds=1)) == FaultEffects()
    assert in_force(faults, NOW) == FaultEffects(capacity_scale=0.75, heater_stuck_on=False)
    assert in_force(faults, later) == FaultEffects(output_scale=0.5, heater_stuck_on=True)


def soc(flight: Flight) -> float:
    return flight.spacecraft.power_readings().state_of_charge_pct


def test_a_degraded_cell_keeps_state_of_charge_at_its_onset_and_it_falls_faster(tmp_path):
    clean = Flight(tmp_path / "clean", pointed(AdcsMode.SUN), SoftwareState(), energy_wh=40.0)
    faulted = Flight(tmp_path / "faulted", pointed(AdcsMode.SUN), SoftwareState(), energy_wh=40.0)
    before = soc(faulted)
    faulted.spacecraft.take_faults(FaultEffects(capacity_scale=0.75))

    assert soc(faulted) == pytest.approx(before)
    assert faulted.spacecraft.state.energy_wh == pytest.approx(30.0)

    # An orbit at rest, eclipse included, with the platform drawing as usual.
    later = NOW + timedelta(minutes=95)
    clean.spacecraft.advance_to(later)
    faulted.spacecraft.advance_to(later)
    clean_change = soc(clean) - before
    faulted_change = soc(faulted) - before

    assert clean_change != pytest.approx(0, abs=0.5)
    assert abs(faulted_change) == pytest.approx(abs(clean_change) / 0.75, rel=0.05)


def test_clearing_a_degraded_cell_gives_back_capacity_but_not_energy(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState(), energy_wh=40.0)
    flight.spacecraft.take_faults(FaultEffects(capacity_scale=0.75))
    flight.spacecraft.take_faults(FaultEffects())

    assert flight.spacecraft.state.energy_wh == pytest.approx(30.0)


def test_a_lost_string_takes_its_share_of_solar_input_at_the_same_sun_angle(tmp_path):
    clean = Flight(tmp_path / "clean", pointed(AdcsMode.SUN), SoftwareState())
    faulted = Flight(tmp_path / "faulted", pointed(AdcsMode.SUN), SoftwareState())
    faulted.spacecraft.take_faults(FaultEffects(output_scale=2 / 3))

    clean.fly_until(
        lambda flight: flight.spacecraft.power_readings().solar_input_w > 10, at_most=6000
    )
    faulted.fly(clean.seconds)

    clean_input = clean.spacecraft.power_readings().solar_input_w
    assert clean_input > 10
    assert faulted.spacecraft.power_readings().solar_input_w == pytest.approx(clean_input * 2 / 3)


def momentum(flight: Flight) -> list[float]:
    """The body's and the wheels' angular momentum together, in the body frame."""
    attitude = flight.spacecraft.state.attitude
    figures = flight.spacecraft.attitude_figures
    return [
        figures.inertia_kg_m2[axis] * attitude.body_rate_rad_s[axis]
        + figures.wheel_inertia_kg_m2 * attitude.wheel_speed_rad_s[axis]
        for axis in range(3)
    ]


def test_a_seized_wheel_hands_its_momentum_to_the_body_and_stays_stopped(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.NADIR))
    flight.fly(120)
    before = momentum(flight)
    flight.spacecraft.take_faults(FaultEffects(seized_wheel=X))

    assert momentum(flight) == pytest.approx(before, abs=1e-12)
    assert flight.spacecraft.state.attitude.wheel_speed_rad_s[X] == 0.0
    flight.fly(30)
    assert flight.spacecraft.state.attitude.wheel_speed_rad_s[X] == 0.0


def test_nadir_cant_hold_once_wheel_x_seizes_and_sun_holds_on_the_magnetorquers(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.NADIR))
    flight.fly(60)
    flight.spacecraft.take_faults(FaultEffects(seized_wheel=X))

    lost = flight.fly_until(lambda each: math.degrees(each.pointing_error()) > 5, at_most=1800)
    flight.software.receive(ADCS_MODE_SUN, NOW + timedelta(seconds=flight.seconds))
    flight.fly(1800)
    errors, steering_x = [], 0
    for _ in range(3600):
        flight.fly(1)
        errors.append(math.degrees(flight.pointing_error()))
        steering_x += flight.software.state.wheel_unanswered_s[X] >= 10

    # Measured: NADIR lost after 71 s, and SUN then held within 0.6°.
    assert lost < 600
    assert flight.mode is AdcsMode.SUN
    assert max(errors) < 5
    # Given up on, wheel X leaves its axis to the magnetorquers. Measured: 269 s of the hour.
    assert steering_x > 120


def test_nadir_isnt_held_on_the_magnetorquers(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState(adcs_mode=AdcsMode.NADIR))
    flight.fly(60)
    flight.spacecraft.take_faults(FaultEffects(seized_wheel=X))
    errors = []
    for _ in range(30):
        flight.fly(60)
        errors.append(math.degrees(flight.pointing_error()))

    # It swings as it drifts, so look at the worst minute, not the last.
    assert flight.mode is AdcsMode.NADIR
    assert max(errors) > 5
