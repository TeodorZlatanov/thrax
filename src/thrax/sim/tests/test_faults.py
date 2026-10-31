"""Faults in the physics: each shows only through what the physics reports."""

from datetime import timedelta
from typing import Literal

import pytest

from thrax.sim.faults import (
    ArrayStringLost,
    BatteryCellDegraded,
    HeaterStuck,
    PhysicsFaults,
    ScheduledFault,
    in_force,
)
from thrax.sim.housekeeping import HeaterMode
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.tests.flight import NOW, Flight, pointed
from thrax.sim.tests.onboard import COLD


def stuck(state: Literal["ON", "OFF"]) -> PhysicsFaults:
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
    flight.spacecraft.take_faults(PhysicsFaults())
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

    assert in_force(faults, NOW - timedelta(seconds=1)) == PhysicsFaults()
    assert in_force(faults, NOW) == PhysicsFaults(capacity_scale=0.75, heater_stuck_on=False)
    assert in_force(faults, later) == PhysicsFaults(output_scale=0.5, heater_stuck_on=True)
