import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.sim.app import create_app
from thrax.sim.onboard.schedule import decode_insert
from thrax.sim.onboard.software import HousekeepingDue, OnboardSoftware, SoftwareState
from thrax.sim.onboard.telecommand import decode_tc_frame
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.tests.onboard import COLD, TUMBLING, Charged, onboard_software
from thrax.sim.tests.recorded_orbit import RECORDED_EPOCH, store_recorded_element_set
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME, with_packet
from thrax.sim.tests.recorded_schedule import TIME_TAGGED_PING, TIME_TAGGED_PING_AT
from thrax.sim.tests.recorded_time import SET_ONBOARD_TIME

SET_AT = datetime(2026, 10, 29, 12, 0, tzinfo=UTC)
A_DAY_LATER = SET_AT + timedelta(days=1)


def drifting(offset_s: float = 0.0) -> OnboardSoftware:
    """An Onboard Software whose clock was set `offset_s` ahead at `SET_AT`, gaining 1 s a day."""
    return onboard_software(
        SoftwareState(clock_set_at=SET_AT, clock_offset_s=offset_s), clock_drift_s_per_day=1.0
    )


def test_the_clock_gains_a_second_a_day_from_when_it_was_set():
    software = drifting()

    assert software.clock_offset_s(SET_AT) == 0.0
    assert software.clock_offset_s(SET_AT + timedelta(hours=6)) == pytest.approx(0.25)
    assert software.clock_offset_s(A_DAY_LATER) == pytest.approx(1.0)
    assert software.onboard_time(A_DAY_LATER) == A_DAY_LATER + timedelta(seconds=1)


def test_the_offset_it_was_set_with_carries_on_drifting():
    assert drifting(offset_s=-0.5).clock_offset_s(A_DAY_LATER) == pytest.approx(0.5)


def test_housekeeping_and_the_store_carry_onboard_time():
    software = drifting()

    software.tick(A_DAY_LATER, Charged())

    [housekeeping] = software.take_packets(10_000)
    assert isinstance(housekeeping, HousekeepingDue)
    assert housekeeping.onboard_time == A_DAY_LATER + timedelta(seconds=1)
    [recorded] = software.state.store
    assert recorded.onboard_time == A_DAY_LATER + timedelta(seconds=1)


def test_reports_carry_onboard_time():
    software = drifting()

    software.receive(RECORDED_PING_FRAME, A_DAY_LATER)

    reports = software.take_reports(10_000)
    assert [report.subtype for report in reports] == [1, 2, 7]
    assert {report.onboard_time for report in reports} == {A_DAY_LATER + timedelta(seconds=1)}


def test_the_clock_is_saved_and_loaded_unchanged(tmp_path):
    state = SoftwareState(clock_set_at=SET_AT, clock_offset_s=0.375)
    store = OnboardStateStore(tmp_path)

    store.save(
        OnboardState(energy_wh=50.0, at=SET_AT, frames_sent=0, packets_sent=0, software=state)
    )

    assert (
        store.load_or_start_full(
            SET_AT, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
        ).software
        == state
    )


def test_a_stage_10_state_file_loads_with_the_clock_set_true_at_its_time(tmp_path):
    store = OnboardStateStore(tmp_path)
    store.save(OnboardState(energy_wh=50.0, at=SET_AT, frames_sent=0, packets_sent=0))
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    del saved["software"]["clock_set_at"]
    del saved["software"]["clock_offset_s"]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        A_DAY_LATER, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    ).software

    assert (loaded.clock_set_at, loaded.clock_offset_s) == (SET_AT, 0.0)


def test_a_fresh_spacecraft_starts_with_its_clock_set_true(tmp_path):
    loaded = OnboardStateStore(tmp_path).load_or_start_full(
        SET_AT, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )

    assert (loaded.software.clock_set_at, loaded.software.clock_offset_s) == (SET_AT, 0.0)


def test_the_clock_keeps_drifting_while_thrax_is_off(tmp_path):
    state, orbit_data = tmp_path / "state", tmp_path / "orbit-data"
    state.mkdir()
    orbit_data.mkdir()
    store_recorded_element_set(orbit_data)
    start = RECORDED_EPOCH.replace(second=0, microsecond=0) + timedelta(hours=1)
    now = start + timedelta(days=1)
    OnboardStateStore(state).save(
        OnboardState(
            energy_wh=50.0,
            at=start,
            frames_sent=0,
            packets_sent=0,
            software=SoftwareState(last_valid_command=start, clock_set_at=start),
        )
    )

    with TestClient(create_app(state_folder=state, orbit_data_folder=orbit_data, now=lambda: now)):
        pass

    store = (
        OnboardStateStore(state)
        .load_or_start_full(
            now, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
        )
        .software.store
    )
    last = store[-1]
    assert last.onboard_time - now == pytest.approx(
        timedelta(seconds=1), abs=timedelta(milliseconds=1)
    )


def test_set_onboard_time_brings_the_offset_to_zero_and_it_drifts_again_from_there():
    software = drifting(offset_s=0.25)
    request_id = SET_ONBOARD_TIME[5:9]

    software.receive(SET_ONBOARD_TIME, A_DAY_LATER)

    assert [(report.subtype, report.source_data) for report in software.take_reports(10_000)] == [
        (1, request_id),
        (7, request_id),
    ]
    assert software.clock_offset_s(A_DAY_LATER) == 0.0
    assert software.clock_offset_s(A_DAY_LATER + timedelta(hours=12)) == pytest.approx(0.5)


def test_set_onboard_times_own_reports_carry_the_time_before_and_after_it_ran():
    software = drifting()

    software.receive(SET_ONBOARD_TIME, A_DAY_LATER)

    acceptance, completion = software.take_reports(10_000)
    assert acceptance.onboard_time == A_DAY_LATER + timedelta(seconds=1)
    assert completion.onboard_time == A_DAY_LATER


def test_set_onboard_time_with_an_argument_is_refused():
    # One octet more before the packet's CRC, which with_packet makes valid again.
    packet = bytearray(SET_ONBOARD_TIME[5:-4] + b"\x01\0\0")
    packet[4:6] = (int.from_bytes(packet[4:6]) + 1).to_bytes(2)
    with_argument = with_packet(SET_ONBOARD_TIME, bytes(packet))
    software = drifting(offset_s=0.25)

    software.receive(with_argument, A_DAY_LATER)

    [refusal] = software.take_reports(10_000)
    assert (refusal.subtype, refusal.source_data[-1]) == (2, 2)
    assert software.clock_offset_s(A_DAY_LATER) == pytest.approx(1.25)


def fast_at_the_pings_release() -> SoftwareState:
    """A clock set 0.5 s fast a day before the time-tagged PING is due, so 1.5 s fast by then.

    Not a whole second, so the Sim Clock's ticks fall clear of the moment it reads the release time.
    """
    return SoftwareState(clock_set_at=TIME_TAGGED_PING_AT - timedelta(days=1), clock_offset_s=0.5)


def test_an_entry_runs_early_by_the_offset_when_the_onboard_clock_reaches_its_time():
    software = onboard_software(fast_at_the_pings_release(), clock_drift_s_per_day=1.0)
    software.receive(TIME_TAGGED_PING, TIME_TAGGED_PING_AT - timedelta(hours=1))
    software.take_reports(10_000)

    # The onboard clock reads 17:59:59.5 at the first tick and 18:00:00.5 at the second.
    software.tick(TIME_TAGGED_PING_AT - timedelta(seconds=2), Charged())
    assert len(software.state.schedule) == 1
    software.tick(TIME_TAGGED_PING_AT - timedelta(seconds=1), Charged())

    assert software.state.schedule == ()
    held = software.state.held_reports
    assert [report.subtype for report in held] == [1, 2, 7]
    for report in held:
        assert report.onboard_time == pytest.approx(
            TIME_TAGGED_PING_AT, abs=timedelta(milliseconds=1)
        )


def test_an_insert_is_refused_once_the_onboard_clock_has_passed_its_time():
    software = onboard_software(fast_at_the_pings_release(), clock_drift_s_per_day=1.0)

    software.receive(TIME_TAGGED_PING, TIME_TAGGED_PING_AT - timedelta(seconds=1))

    acceptance = software.take_reports(10_000)[0]
    assert (acceptance.subtype, acceptance.source_data[-1]) == (2, 7)


def test_the_catch_up_runs_an_entry_when_the_onboard_clock_reached_its_time(tmp_path):
    state, orbit_data = tmp_path / "state", tmp_path / "orbit-data"
    state.mkdir()
    orbit_data.mkdir()
    store_recorded_element_set(orbit_data)
    start = RECORDED_EPOCH.replace(second=0, microsecond=0) + timedelta(hours=1)
    release = start + timedelta(minutes=30, seconds=20)
    entry = decode_insert(decode_tc_frame(TIME_TAGGED_PING).application_data)
    OnboardStateStore(state).save(
        OnboardState(
            energy_wh=90.0,
            at=start,
            frames_sent=0,
            packets_sent=0,
            software=SoftwareState(
                last_valid_command=start,
                clock_set_at=release - timedelta(days=2),
                schedule=(replace(entry, release_time=release),),
            ),
        )
    )
    now = start + timedelta(hours=1)

    with TestClient(create_app(state_folder=state, orbit_data_folder=orbit_data, now=lambda: now)):
        pass

    software = (
        OnboardStateStore(state)
        .load_or_start_full(
            now, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
        )
        .software
    )
    assert software.schedule == ()
    completion = next(report for report in software.held_reports if report.subtype == 7)
    assert completion.onboard_time == pytest.approx(release, abs=timedelta(milliseconds=1))


def test_a_clock_jump_moves_the_offset_by_its_minutes_and_set_onboard_time_rights_it():
    software = drifting(offset_s=0.5)
    software.jump_clock(A_DAY_LATER, -10 * 60)

    assert software.clock_offset_s(A_DAY_LATER) == pytest.approx(1.5 - 600)
    assert software.clock_offset_s(A_DAY_LATER + timedelta(days=1)) == pytest.approx(2.5 - 600)

    software.receive(SET_ONBOARD_TIME, A_DAY_LATER + timedelta(days=1))
    assert software.clock_offset_s(A_DAY_LATER + timedelta(days=1)) == 0.0
