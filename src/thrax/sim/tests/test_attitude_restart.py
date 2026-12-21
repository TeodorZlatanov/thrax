"""The attitude and the ADCS mode through a restart: the state file and the catch-up."""

import base64
import json
import math
import struct
from dataclasses import replace
from datetime import timedelta

import pytest

from thrax.element_sets.store import ElementSetStore
from thrax.pointing.law import IMAGER_AXIS, AdcsMode
from thrax.pointing.rotation import cross, dot, from_axes, norm, scale, subtract, unit
from thrax.sim.attitude import RPM, AttitudeState
from thrax.sim.catch_up import catch_up
from thrax.sim.housekeeping import (
    SOURCE_DATA_LENGTH_BEFORE_ATTITUDE,
    SOURCE_DATA_LENGTH_BEFORE_LOADS,
    SOURCE_DATA_LENGTH_BEFORE_THERMAL,
    OnboardMode,
    source_data,
)
from thrax.sim.onboard.adcs import pointing_error_rad
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.power import PowerFigures
from thrax.sim.spacecraft import SensorReadings, Spacecraft
from thrax.sim.tests.flight import NOW, ORBIT_S, Flight, directions, pointed
from thrax.sim.tests.onboard import ATTITUDE, COLD, THERMAL, TUMBLING, onboard_software
from thrax.sim.tests.recorded_orbit import RECORDED_EPOCH, store_recorded_element_set
from thrax.sim.thermal import Temperatures
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
START = RECORDED_EPOCH.replace(microsecond=0) + timedelta(hours=1)
TURNED = AttitudeState(
    quaternion=(0.5, 0.5, -0.5, 0.5),
    body_rate_rad_s=(0.001, -0.002, 0.003),
    wheel_speed_rad_s=(120.5, -33.25, 400.0),
)


def test_the_attitude_and_the_adcs_mode_are_saved_and_loaded_unchanged(tmp_path):
    software = SoftwareState(adcs_mode=AdcsMode.NADIR, momentum_dumping=True)
    store = OnboardStateStore(tmp_path)
    saved = OnboardState(
        energy_wh=50.0,
        at=START,
        frames_sent=0,
        packets_sent=0,
        software=software,
        attitude=TURNED,
    )

    store.save(saved)
    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert loaded.attitude == TURNED
    assert (loaded.software.adcs_mode, loaded.software.momentum_dumping) == (AdcsMode.NADIR, True)


def test_a_stage_11_state_file_starts_tumbling_in_detumble(tmp_path):
    store = OnboardStateStore(tmp_path)
    store.save(OnboardState(energy_wh=50.0, at=START, frames_sent=0, packets_sent=0))
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    del saved["attitude"]
    del saved["software"]["adcs_mode"]
    del saved["software"]["momentum_dumping"]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert loaded.attitude == TUMBLING
    assert math.degrees(norm(loaded.attitude.body_rate_rad_s)) == pytest.approx(5)
    assert loaded.attitude.wheel_speed_rad_s == (0.0, 0.0, 0.0)
    assert loaded.software.adcs_mode is AdcsMode.DETUMBLE


def test_a_fresh_spacecraft_starts_tumbling_in_detumble(tmp_path):
    loaded = OnboardStateStore(tmp_path).load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert loaded.attitude == TUMBLING
    assert loaded.software.adcs_mode is AdcsMode.DETUMBLE


def caught_up(folder, attitude: AttitudeState, mode: AdcsMode, *, hours: float):
    store_recorded_element_set(folder)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=80.0, at=START, frames_sent=0, packets_sent=0, attitude=attitude),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(folder)),
    )
    software = onboard_software(SoftwareState(adcs_mode=mode))
    catch_up(spacecraft, software, START + timedelta(hours=hours))
    return spacecraft, software


def test_a_detumble_through_a_gap_of_over_two_orbits_ends_settled_in_sun(tmp_path):
    spacecraft, software = caught_up(tmp_path, TUMBLING, AdcsMode.DETUMBLE, hours=4)

    readings = spacecraft.readings()
    assert software.state.adcs_mode is AdcsMode.SUN
    assert pointing_error_rad(AdcsMode.SUN, readings) < 1e-6
    assert norm(readings.body_rate_rad_s) == 0


def test_a_detumble_through_a_short_gap_is_left_running(tmp_path):
    spacecraft, software = caught_up(tmp_path, TUMBLING, AdcsMode.DETUMBLE, hours=1)

    assert software.state.adcs_mode is AdcsMode.DETUMBLE
    assert spacecraft.state.attitude == TUMBLING


def test_nadir_through_a_gap_ends_on_the_earth_turning_with_the_orbit(tmp_path):
    spacecraft, software = caught_up(tmp_path, TURNED, AdcsMode.NADIR, hours=5.5)

    readings = spacecraft.readings()
    assert software.state.adcs_mode is AdcsMode.NADIR
    assert pointing_error_rad(AdcsMode.NADIR, readings) < 1e-6
    assert readings.nadir_direction is not None and readings.velocity_direction is not None
    normal = cross(readings.velocity_direction, readings.nadir_direction)
    rate = readings.body_rate_rad_s
    # The orbit's turn about its normal; the rest is about the imager's axis, after the Sun.
    assert dot(rate, normal) == pytest.approx(readings.orbit_rate_rad_s, rel=1e-6)
    after_the_sun = subtract(rate, scale(normal, readings.orbit_rate_rad_s))
    assert norm(cross(after_the_sun, IMAGER_AXIS)) < 1e-6 * norm(rate)


@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.NADIR])
def test_an_orbit_caught_up_leaves_the_battery_the_heat_and_the_wheels_as_flying_would(
    tmp_path, mode
):
    begin = replace(pointed(mode), wheel_speed_rad_s=(100.0, -60.0, 40.0))
    warm = Temperatures(
        solar_array_c=-40.0, structure_c=5.0, battery_c=10.0, onboard_computer_c=5.0
    )
    flown = Flight(
        tmp_path / "flown",
        begin,
        SoftwareState(adcs_mode=mode),
        energy_wh=60.0,
        temperatures=warm,
    )
    gap = Flight(
        tmp_path / "gap", begin, SoftwareState(adcs_mode=mode), energy_wh=60.0, temperatures=warm
    )

    flown.fly(ORBIT_S)
    catch_up(gap.spacecraft, gap.software, NOW + timedelta(seconds=ORBIT_S))

    after_flight, after_gap = flown.spacecraft.state, gap.spacecraft.state
    # Measured: within 0.001 Wh, 0.1 °C and 3 rpm.
    assert after_gap.energy_wh == pytest.approx(after_flight.energy_wh, abs=0.05)
    for node in ("solar_array_c", "structure_c", "battery_c", "onboard_computer_c"):
        assert getattr(after_gap.temperatures, node) == pytest.approx(
            getattr(after_flight.temperatures, node), abs=2
        )
    for caught, flying in zip(
        after_gap.attitude.wheel_speed_rad_s, after_flight.attitude.wheel_speed_rad_s, strict=True
    ):
        assert caught / RPM == pytest.approx(flying / RPM, abs=100)


def test_a_change_to_sun_as_thrax_stops_leaves_the_wheels_as_flying_would(tmp_path):
    begin = replace(pointed(AdcsMode.NADIR), wheel_speed_rad_s=(1000 * RPM, -600 * RPM, 400 * RPM))
    flown = Flight(tmp_path / "flown", begin, SoftwareState(adcs_mode=AdcsMode.SUN))
    gap = Flight(tmp_path / "gap", begin, SoftwareState(adcs_mode=AdcsMode.SUN))

    flown.fly(1200)
    catch_up(gap.spacecraft, gap.software, NOW + timedelta(seconds=1200))

    caught = gap.spacecraft.state.attitude.wheel_speed_rad_s
    flying = flown.spacecraft.state.attitude.wheel_speed_rad_s
    assert [speed / RPM for speed in caught] == pytest.approx(
        [speed / RPM for speed in flying], abs=100
    )


ARRAYS_ON_PLUS_Z = {
    # From the directions to the Sun and the nadir, and of travel.
    AdcsMode.SUN: lambda sun, nadir, travel: (unit(cross(travel, nadir)), sun),
    AdcsMode.NADIR: lambda sun, nadir, travel: (travel, scale(nadir, -1)),
}


def out_of_limits(readings: SensorReadings) -> set[str]:
    """What balkan2.xml would raise a WARN for, but for the pointing error."""
    fullest_rpm = max(abs(speed) for speed in readings.wheel_speed_rad_s) / RPM
    within = {
        "BAT_SOC": readings.state_of_charge_pct >= 40,
        "BUS_LOAD": readings.bus_load_w <= 20,
        "RW": fullest_rpm <= 4800,
        "BAT_T": 0 <= readings.battery_temperature_c <= 45,
        "OBC_T": -20 <= readings.onboard_computer_temperature_c <= 75,
        "SA_T": -80 <= readings.solar_array_temperature_c <= 100,
        "STR_T": -40 <= readings.structure_temperature_c <= 85,
    }
    return {name for name, inside in within.items() if not inside}


@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.NADIR])
def test_an_attitude_saved_with_the_arrays_on_plus_z_turns_and_raises_no_other_alarm(
    tmp_path, mode
):
    wanted, z = ARRAYS_ON_PLUS_Z[mode](*directions(NOW))
    x = unit(subtract(wanted, scale(z, dot(wanted, z))))
    saved = AttitudeState(quaternion=from_axes(x, cross(z, x), z))
    flight = Flight(tmp_path, saved, SoftwareState(adcs_mode=mode))

    alarms, worst = set(), 0.0
    for _ in range(300):
        flight.fly(1)
        worst = max(worst, math.degrees(flight.pointing_error()))
        alarms |= out_of_limits(flight.spacecraft.readings())
    settled = flight.pointing_error()

    assert flight.mode is mode
    assert flight.software.state.mode is OnboardMode.NOMINAL
    assert settled < math.radians(1)
    # In SUN the arrays start a quarter turn off, past POINT_ERR's 5° WARN limit. In NADIR the
    # imager already looks down, and only the turn about it is new.
    assert (worst > 5) == (mode is AdcsMode.SUN)
    assert alarms == set()


def test_a_stage_11_onboard_store_keeps_its_samples_with_the_attitude_at_zero(tmp_path):
    flown, saved_to = tmp_path / "flown", tmp_path / "state"
    flown.mkdir()
    saved_to.mkdir()
    _, software = caught_up(flown, TURNED, AdcsMode.SUN, hours=1)
    recorded = software.state.store
    store = OnboardStateStore(saved_to)
    store.save(
        OnboardState(
            energy_wh=50.0, at=START, frames_sent=0, packets_sent=0, software=software.state
        )
    )
    saved = json.loads((saved_to / STATE_FILE_NAME).read_text())
    del saved["software"]["store_sample_length"]
    saved["software"]["store"] = base64.b64encode(
        b"".join(
            struct.pack(">q", round(sample.onboard_time.timestamp() * 1_000_000))
            + source_data(sample.sample)[:SOURCE_DATA_LENGTH_BEFORE_ATTITUDE]
            for sample in recorded
        )
    ).decode("ascii")
    (saved_to / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    kept = loaded.software.store
    assert [sample.onboard_time for sample in kept] == [s.onboard_time for s in recorded]
    assert [sample.sample.store_count for sample in kept] == [
        s.sample.store_count for s in recorded
    ]
    assert {sample.sample.adcs_mode for sample in kept} == {None}


def test_a_stage_12_onboard_store_keeps_its_samples_with_the_loads_at_zero(tmp_path):
    flown, saved_to = tmp_path / "flown", tmp_path / "state"
    flown.mkdir()
    saved_to.mkdir()
    _, software = caught_up(flown, TURNED, AdcsMode.SUN, hours=1)
    recorded = software.state.store
    store = OnboardStateStore(saved_to)
    store.save(
        OnboardState(
            energy_wh=50.0, at=START, frames_sent=0, packets_sent=0, software=software.state
        )
    )
    saved = json.loads((saved_to / STATE_FILE_NAME).read_text())
    saved["software"]["store_sample_length"] = SOURCE_DATA_LENGTH_BEFORE_LOADS
    saved["software"]["store"] = base64.b64encode(
        b"".join(
            struct.pack(">q", round(sample.onboard_time.timestamp() * 1_000_000))
            + source_data(sample.sample)[:SOURCE_DATA_LENGTH_BEFORE_LOADS]
            for sample in recorded
        )
    ).decode("ascii")
    (saved_to / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    kept = loaded.software.store
    assert [sample.onboard_time for sample in kept] == [s.onboard_time for s in recorded]
    assert {sample.sample.adcs_mode for sample in kept} == {AdcsMode.SUN}
    assert {sample.sample.adcs_load_w for sample in kept} == {0.0}
    assert {sample.sample.bus_load_w for sample in kept} == {s.sample.bus_load_w for s in recorded}


def test_a_stage_13_onboard_store_keeps_its_samples_with_the_temperatures_at_zero(tmp_path):
    flown, saved_to = tmp_path / "flown", tmp_path / "state"
    flown.mkdir()
    saved_to.mkdir()
    _, software = caught_up(flown, TURNED, AdcsMode.SUN, hours=1)
    recorded = software.state.store
    store = OnboardStateStore(saved_to)
    store.save(
        OnboardState(
            energy_wh=50.0, at=START, frames_sent=0, packets_sent=0, software=software.state
        )
    )
    saved = json.loads((saved_to / STATE_FILE_NAME).read_text())
    saved["software"]["store_sample_length"] = SOURCE_DATA_LENGTH_BEFORE_THERMAL
    saved["software"]["store"] = base64.b64encode(
        b"".join(
            struct.pack(">q", round(sample.onboard_time.timestamp() * 1_000_000))
            + source_data(sample.sample)[:SOURCE_DATA_LENGTH_BEFORE_THERMAL]
            for sample in recorded
        )
    ).decode("ascii")
    (saved_to / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    kept = loaded.software.store
    assert [sample.onboard_time for sample in kept] == [s.onboard_time for s in recorded]
    assert {sample.sample.adcs_mode for sample in kept} == {AdcsMode.SUN}
    assert {sample.sample.battery_temperature_c for sample in kept} == {0.0}
    assert {sample.sample.heater_mode for sample in kept} == {None}
    assert [sample.sample.adcs_load_w for sample in kept] == [
        s.sample.adcs_load_w for s in recorded
    ]


def test_the_catch_up_records_the_settled_attitude(tmp_path):
    _, software = caught_up(tmp_path, TURNED, AdcsMode.SUN, hours=1)

    last = software.state.store[-1].sample
    assert len(software.state.store) == 60
    assert last.adcs_mode is AdcsMode.SUN
    assert last.pointing_error_deg < 0.01
    assert last.body_rate_deg_s == (0.0, 0.0, 0.0)
    # The settled wheels' load, the magnetorquers off.
    wheels_rpm = sum(abs(speed) for speed in last.wheel_speed_rpm)
    assert last.adcs_load_w == pytest.approx(0.5 + 0.1 * wheels_rpm / 1000, abs=0.01)
    assert last.bus_load_w == pytest.approx(
        last.onboard_computer_load_w
        + last.adcs_load_w
        + last.uhf_radio_load_w
        + last.heater_load_w
        + 7.9,
        abs=0.02,
    )


def sawtooth(share: float, seconds: float) -> float:
    """A wheel's share of its momentum after `seconds` of 2e-7 N·m, falling to 20% past 80%."""
    share += 2e-7 * seconds / 0.0162
    while share > 0.8:
        share -= 0.6
    return share


def test_the_wheels_follow_the_closed_form_sawtooth_through_days_off(tmp_path):
    top = ATTITUDE.wheel_top_speed_rad_s
    shares = (0.1, 0.5, 0.75)
    start = replace(pointed(AdcsMode.SUN), wheel_speed_rad_s=tuple(share * top for share in shares))

    spacecraft, _ = caught_up(tmp_path, start, AdcsMode.SUN, hours=3 * 24)

    wheels = spacecraft.state.attitude.wheel_speed_rad_s
    expected = [sawtooth(share, 3 * 86_400) for share in shares]
    assert [speed / top for speed in wheels] == pytest.approx(expected, abs=1e-9)
