import json
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.astro.eclipse import find_eclipses
from thrax.astro.propagation import Orbit
from thrax.sim.app import create_app
from thrax.sim.housekeeping import OnboardMode, SafeReason
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import OnboardState, OnboardStateStore
from thrax.sim.power import PowerFigures
from thrax.sim.tests.onboard import onboard_software
from thrax.sim.tests.recorded_commands import SET_MODE_SAFE
from thrax.sim.tests.recorded_orbit import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    store_recorded_element_set,
)
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME, recorded_packet, with_packet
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

    loaded = store.load_or_start_full(START, full_energy_wh=99.0)
    assert loaded.software == software.state


def test_a_stage_8_state_file_loads_as_nominal_with_the_transmitter_on(tmp_path):
    (tmp_path / "onboard-state.json").write_text(
        json.dumps(
            {"energy_wh": 50.0, "at": START.isoformat(), "frames_sent": 3, "packets_sent": 9}
        )
    )

    loaded = OnboardStateStore(tmp_path).load_or_start_full(START, full_energy_wh=99.0)

    assert loaded.software == SoftwareState(last_valid_command=START)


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
    return OnboardStateStore(state).load_or_start_full(now, full_energy_wh=99.0).software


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
    assert at < software.safe_since <= at + timedelta(minutes=1)
