import json
from dataclasses import replace
from datetime import datetime, timedelta
from itertools import pairwise

import pytest
from fastapi.testclient import TestClient

from thrax.astro.eclipse import find_eclipses
from thrax.astro.propagation import Orbit
from thrax.sim.app import create_app
from thrax.sim.housekeeping import OnboardMode, SafeReason
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.schedule import ScheduleEntry, decode_insert
from thrax.sim.onboard.software import FailureReason, HousekeepingDue, SoftwareState
from thrax.sim.onboard.telecommand import decode_tc_frame
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.power import PowerFigures
from thrax.sim.tests.onboard import COLD, TUMBLING, Charged, onboard_software
from thrax.sim.tests.recorded_commands import SET_MODE_SAFE
from thrax.sim.tests.recorded_orbit import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    store_recorded_element_set,
)
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME, recorded_packet, with_packet
from thrax.sim.tests.recorded_schedule import TIME_TAGGED_PING, TIME_TAGGED_TX_OFF
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
START = RECORDED_EPOCH.replace(microsecond=0) + timedelta(hours=1)
WATCHDOG = timedelta(hours=48)


def checked(state: SoftwareState, utc: datetime, state_of_charge_pct: float = 87.0):
    software = onboard_software(state)
    software.check_safe_mode(utc, state_of_charge_pct)
    return software.state


@pytest.mark.parametrize(("state_of_charge", "mode"), [(19.99, "SAFE"), (20.0, "NOMINAL")])
def test_a_state_of_charge_below_20_percent_enters_safe_mode(state_of_charge, mode):
    state = checked(SoftwareState(last_valid_command=START), START, state_of_charge)

    assert state.mode is OnboardMode[mode]
    if mode == "SAFE":
        assert (state.safe_reason, state.safe_since) == (SafeReason.LOW_CHARGE, START)
        assert (state.interval_s, state.transmitter_on) == (10, True)


def test_the_watchdog_runs_out_48_hours_after_the_last_valid_command():
    fresh = SoftwareState(last_valid_command=START)

    assert checked(fresh, START + WATCHDOG - timedelta(seconds=1)).mode is OnboardMode.NOMINAL
    state = checked(fresh, START + WATCHDOG + timedelta(minutes=30))
    assert (state.mode, state.safe_reason) == (OnboardMode.SAFE, SafeReason.WATCHDOG)
    # Timed when it ran out, even when it is noticed later.
    assert state.safe_since == START + WATCHDOG


def test_a_valid_command_resets_the_watchdog_and_a_failed_one_doesnt():
    software = onboard_software(SoftwareState(last_valid_command=START))
    later = START + timedelta(hours=40)
    software.receive(RECORDED_PING_FRAME, later)
    assert software.state.last_valid_command == later

    unknown = with_packet(
        RECORDED_PING_FRAME, recorded_packet()[:8] + b"\x63" + recorded_packet()[9:]
    )
    software.receive(unknown, later + timedelta(hours=1))
    assert software.state.last_valid_command == later


def test_nothing_onboard_returns_to_nominal():
    software = onboard_software(SoftwareState(last_valid_command=START))
    software.check_safe_mode(START, 19.0)

    software.check_safe_mode(START + timedelta(hours=2), 95.0)

    assert software.state.mode is OnboardMode.SAFE


def test_the_onboard_softwares_state_is_saved_and_loaded_unchanged(tmp_path):
    software = onboard_software(SoftwareState(last_valid_command=START))
    software.receive(SET_MODE_SAFE, START)
    store = OnboardStateStore(tmp_path)
    saved = OnboardState(energy_wh=50.0, at=START, frames_sent=3, packets_sent=9)

    store.save(replace(saved, software=software.state))

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )
    assert loaded.software == software.state


def test_a_stage_8_state_file_loads_as_nominal_with_the_transmitter_on(tmp_path):
    (tmp_path / "onboard-state.json").write_text(
        json.dumps(
            {"energy_wh": 50.0, "at": START.isoformat(), "frames_sent": 3, "packets_sent": 9}
        )
    )

    loaded = OnboardStateStore(tmp_path).load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert loaded.software == SoftwareState(
        last_valid_command=START, clock_set_at=START, adcs_mode=AdcsMode.DETUMBLE
    )


@pytest.fixture
def folders(tmp_path):
    state, orbit_data = tmp_path / "sim-state", tmp_path / "orbit-data"
    state.mkdir()
    orbit_data.mkdir()
    store_recorded_element_set(orbit_data)
    return state, orbit_data


def start_simulator(folders, now: datetime, saved: OnboardState) -> SoftwareState:
    """Run the Simulator at `now` from `saved`, and return the Onboard Software it saved."""
    state, orbit_data = folders
    OnboardStateStore(state).save(saved)
    with TestClient(create_app(state_folder=state, orbit_data_folder=orbit_data, now=lambda: now)):
        pass
    return (
        OnboardStateStore(state)
        .load_or_start_full(
            now, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
        )
        .software
    )


def test_after_49_hours_off_it_starts_in_safe_mode_from_when_the_watchdog_ran_out(folders):
    saved = OnboardState(
        energy_wh=FIGURES.battery_capacity_wh,
        at=START,
        frames_sent=0,
        packets_sent=0,
        software=SoftwareState(last_valid_command=START - timedelta(hours=1)),
    )

    software = start_simulator(folders, START + timedelta(hours=48), saved)

    assert (software.mode, software.safe_reason) == (OnboardMode.SAFE, SafeReason.WATCHDOG)
    assert software.safe_since == START + timedelta(hours=47)


def test_a_battery_that_crosses_20_percent_while_thrax_is_off_enters_safe_mode_then(folders):
    orbit = Orbit(RECORDED_ELEMENT_SET)
    eclipses = find_eclipses(orbit, start=START, end=START + timedelta(hours=3))
    eclipse = next(eclipse for eclipse in eclipses if not eclipse.cut_at_start)
    # 20.2% at the start of the eclipse: 15.5 W drains it below 20% within the first minute.
    at = eclipse.entry + timedelta(seconds=5)
    saved = OnboardState(
        energy_wh=0.202 * FIGURES.battery_capacity_wh,
        at=at,
        frames_sent=0,
        packets_sent=0,
        software=SoftwareState(last_valid_command=at),
    )

    software = start_simulator(folders, at + timedelta(minutes=10), saved)

    assert (software.mode, software.safe_reason) == (OnboardMode.SAFE, SafeReason.LOW_CHARGE)
    assert software.safe_since is not None
    # Timed to the catch-up's step: the whole 10 s after it crossed, within its first minute.
    assert at < software.safe_since <= at + timedelta(minutes=2)
    assert software.safe_since.second % 10 == 0


def entry(frame: bytes, release_time: datetime) -> ScheduleEntry:
    """The recorded insert's Command, stored to run at `release_time` instead."""
    return replace(
        decode_insert(decode_tc_frame(frame).application_data), release_time=release_time
    )


def saved_with(
    schedule: tuple[ScheduleEntry, ...], *, energy_fraction: float = 1.0
) -> OnboardState:
    return OnboardState(
        energy_wh=energy_fraction * FIGURES.battery_capacity_wh,
        at=START,
        frames_sent=0,
        packets_sent=0,
        software=SoftwareState(last_valid_command=START, schedule=schedule),
    )


def test_entries_that_fell_due_while_thrax_was_off_run_in_order_each_at_its_own_time(folders):
    ping_at = START + timedelta(minutes=17, seconds=20)
    tx_off_at = START + timedelta(minutes=30, milliseconds=500)
    schedule = (entry(TIME_TAGGED_PING, ping_at), entry(TIME_TAGGED_TX_OFF, tx_off_at))

    software = start_simulator(folders, START + timedelta(hours=1), saved_with(schedule))

    assert software.schedule == ()
    completions = [report.onboard_time for report in software.held_reports if report.subtype == 7]
    assert completions == [ping_at, tx_off_at]
    assert not software.transmitter_on


def test_an_entry_due_after_the_watchdog_ran_out_is_skipped(folders):
    due = START + timedelta(hours=48, minutes=5)
    schedule = (entry(TIME_TAGGED_PING, due),)

    software = start_simulator(folders, START + timedelta(hours=49), saved_with(schedule))

    assert software.safe_reason is SafeReason.WATCHDOG
    [skip] = software.held_reports
    assert (skip.subtype, skip.source_data[4], skip.onboard_time) == (
        4,
        FailureReason.SKIPPED_SUSPENDED,
        due,
    )


def test_a_tx_off_that_ran_while_thrax_was_off_lowers_the_load_for_the_rest_of_the_gap(folders):
    # Half charged, so the battery never fills and caps the difference.
    off_at = START + timedelta(minutes=10)
    now = START + timedelta(hours=1)
    with_window = start_simulator_energy(
        folders, now, saved_with((entry(TIME_TAGGED_TX_OFF, off_at),), energy_fraction=0.5)
    )
    always_on = start_simulator_energy(folders, now, saved_with((), energy_fraction=0.5))

    transmitter_w = load_spacecraft_model().power.transmitter_draw.watts
    assert with_window - always_on == pytest.approx(
        transmitter_w * (now - off_at).total_seconds() / 3600, rel=0.05
    )


def start_simulator_energy(folders, now: datetime, saved: OnboardState) -> float:
    """Run the Simulator at `now` from `saved`, and return the battery energy it saved."""
    state, orbit_data = folders
    OnboardStateStore(state).save(saved)
    with TestClient(create_app(state_folder=state, orbit_data_folder=orbit_data, now=lambda: now)):
        pass
    return (
        OnboardStateStore(state)
        .load_or_start_full(
            now, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
        )
        .energy_wh
    )


def start_simulator_store(
    folders, now: datetime, saved: OnboardState
) -> tuple[HousekeepingDue, ...]:
    """Run the Simulator at `now` from `saved`, and return the Onboard store it saved."""
    state, orbit_data = folders
    OnboardStateStore(state).save(saved)
    with TestClient(create_app(state_folder=state, orbit_data_folder=orbit_data, now=lambda: now)):
        pass
    return (
        OnboardStateStore(state)
        .load_or_start_full(
            now, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
        )
        .software.store
    )


def test_the_store_records_each_whole_minute_while_thrax_was_off(folders):
    now = START + timedelta(hours=2)

    store = start_simulator_store(folders, now, saved_with((), energy_fraction=0.5))

    times = [recorded.onboard_time for recorded in store]
    assert times[0] == START.replace(second=0) + timedelta(minutes=1)
    assert len(times) == 120
    assert all(later - earlier == timedelta(minutes=1) for earlier, later in pairwise(times))


def test_each_minute_recorded_while_thrax_was_off_has_the_power_models_values_then(folders):
    now = START + timedelta(hours=2)

    store = start_simulator_store(folders, now, saved_with((), energy_fraction=0.5))

    charges = [recorded.sample.state_of_charge_pct for recorded in store]
    assert charges[0] == pytest.approx(50.0, abs=0.5)
    assert len(set(charges)) > 10
    sunlit = [recorded for recorded in store if recorded.sample.solar_input_w > 0]
    assert 0 < len(sunlit) < len(store)


def test_a_safe_mode_entry_while_thrax_was_off_shows_in_the_minutes_recorded_after_it(folders):
    saved = OnboardState(
        energy_wh=FIGURES.battery_capacity_wh,
        at=START,
        frames_sent=0,
        packets_sent=0,
        software=SoftwareState(last_valid_command=START - WATCHDOG + timedelta(minutes=30)),
    )

    store = start_simulator_store(folders, START + timedelta(hours=1), saved)

    # The watchdog runs out at 00:30:01, between the minutes recorded at 00:30 and 00:31.
    modes = {
        recorded.onboard_time - START.replace(second=0): recorded.sample.mode for recorded in store
    }
    assert modes[timedelta(minutes=30)] is OnboardMode.NOMINAL
    assert modes[timedelta(minutes=31)] is OnboardMode.SAFE
    assert store[-1].sample.bus_load_w < store[0].sample.bus_load_w


def test_a_stage_10_state_file_loads_with_an_empty_store(tmp_path):
    store = OnboardStateStore(tmp_path)
    store.save(OnboardState(energy_wh=50.0, at=START, frames_sent=3, packets_sent=9))
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    del saved["software"]["store"]
    del saved["dump_frames_sent"]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert (loaded.software.store, loaded.dump_frames_sent) == ((), 0)


def test_the_store_is_saved_and_loaded_unchanged(tmp_path):
    software = onboard_software(SoftwareState(last_valid_command=START))
    for minute in range(3):
        software.tick(START.replace(second=0) + timedelta(minutes=minute), Charged())
    store = OnboardStateStore(tmp_path)

    store.save(
        OnboardState(
            energy_wh=50.0,
            at=START,
            frames_sent=3,
            packets_sent=9,
            dump_frames_sent=2,
            software=software.state,
        )
    )

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )
    assert loaded.software.store == software.state.store
    assert len(loaded.software.store) == 3
    assert loaded.dump_frames_sent == 2


def test_a_store_that_cant_be_read_starts_empty_and_keeps_the_rest_of_the_state(tmp_path):
    software = SoftwareState(last_valid_command=START, mode=OnboardMode.SAFE)
    store = OnboardStateStore(tmp_path)
    store.save(
        OnboardState(energy_wh=42.0, at=START, frames_sent=3, packets_sent=9, software=software)
    )
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    saved["software"]["store"] = "AAAA"
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        START, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert (loaded.energy_wh, loaded.software.mode, loaded.software.store) == (
        42.0,
        OnboardMode.SAFE,
        (),
    )
