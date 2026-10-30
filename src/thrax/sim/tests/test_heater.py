"""The battery heater and its thermostat, live and through a restart."""

import json
from datetime import timedelta

import pytest

from thrax.element_sets.store import ElementSetStore
from thrax.sim.catch_up import catch_up
from thrax.sim.housekeeping import HeaterMode
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.flight import FIGURES, NOW, Flight, pointed
from thrax.sim.tests.onboard import ATTITUDE, COLD, THERMAL, TUMBLING, onboard_software
from thrax.sim.tests.recorded_commands import SET_MODE_SAFE
from thrax.sim.tests.recorded_orbit import store_recorded_element_set
from thrax.sim.thermal import Temperatures
from thrax.sim.true_position import TruePosition


def test_from_minus_5_the_heater_comes_on_at_once_and_draws_1_w(tmp_path):
    cold = Flight(tmp_path / "cold", pointed(AdcsMode.SUN), SoftwareState(), temperatures=COLD)
    warm = Flight(tmp_path / "warm", pointed(AdcsMode.SUN), SoftwareState())

    cold.fly(1)
    warm.fly(1)

    assert cold.software.heater_on
    assert not warm.software.heater_on
    readings = cold.spacecraft.power_readings()
    assert readings.heater_load_w == pytest.approx(1.0)
    assert readings.bus_load_w - warm.spacecraft.power_readings().bus_load_w == pytest.approx(
        1.0, abs=0.01
    )


def test_the_heater_warms_the_battery_and_goes_off_above_10_degrees(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.SUN), SoftwareState(), temperatures=COLD)
    flight.fly(1)

    took = flight.fly_until(lambda f: not f.software.heater_on, at_most=4 * 3600)

    battery = flight.spacecraft.state.temperatures.battery_c
    assert battery == pytest.approx(10.0, abs=0.01)
    # Measured: 2 h 01 min 27 s from -5 °C.
    assert took == pytest.approx(7287, abs=60)
    assert flight.spacecraft.power_readings().heater_load_w == 0


def test_off_keeps_the_heater_off_below_0_degrees(tmp_path):
    flight = Flight(
        tmp_path,
        pointed(AdcsMode.SUN),
        SoftwareState(heater_mode=HeaterMode.OFF),
        temperatures=COLD,
    )

    flight.fly(60)

    assert flight.spacecraft.state.temperatures.battery_c < 0
    assert not flight.software.heater_on
    assert flight.spacecraft.power_readings().heater_load_w == 0


def test_safe_mode_sets_the_heater_to_auto(tmp_path):
    flight = Flight(
        tmp_path,
        pointed(AdcsMode.SUN),
        SoftwareState(heater_mode=HeaterMode.OFF),
        temperatures=COLD,
    )
    flight.fly(1)

    flight.software.receive(SET_MODE_SAFE, NOW + timedelta(seconds=1))
    flight.fly(1)

    assert flight.software.state.heater_mode is HeaterMode.AUTO
    assert flight.software.heater_on


def test_through_a_gap_the_thermostat_switches_and_the_store_records_its_draw(tmp_path):
    store_recorded_element_set(tmp_path)
    spacecraft = Spacecraft(
        OnboardState(
            energy_wh=80.0,
            at=NOW,
            frames_sent=0,
            packets_sent=0,
            attitude=pointed(AdcsMode.SUN),
            temperatures=COLD,
        ),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(tmp_path)),
    )
    software = onboard_software(SoftwareState())

    catch_up(spacecraft, software, NOW + timedelta(hours=6))

    heater = [sample.sample.heater_load_w for sample in software.state.store]
    assert heater[0] == pytest.approx(1.0)
    assert heater[-1] == 0
    switched_off = heater.index(0)
    # Off after 2 h 01 min, as one-second steps have it.
    assert switched_off in (121, 122)
    assert not software.heater_on
    assert spacecraft.state.temperatures.battery_c > 9


def test_the_heater_is_saved_and_a_stage_13_file_starts_in_auto_and_off(tmp_path):
    store = OnboardStateStore(tmp_path)
    software = SoftwareState(heater_mode=HeaterMode.OFF, heater_on=False)
    store.save(
        OnboardState(energy_wh=50.0, at=NOW, frames_sent=0, packets_sent=0, software=software)
    )

    def load() -> SoftwareState:
        return store.load_or_start_full(
            NOW, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
        ).software

    assert (load().heater_mode, load().heater_on) == (HeaterMode.OFF, False)

    store.save(
        OnboardState(
            energy_wh=50.0,
            at=NOW,
            frames_sent=0,
            packets_sent=0,
            software=SoftwareState(heater_on=True),
            temperatures=Temperatures.all_at(-5.0),
        )
    )
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    del saved["software"]["heater_mode"]
    del saved["software"]["heater_on"]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    assert (load().heater_mode, load().heater_on) == (HeaterMode.AUTO, False)
