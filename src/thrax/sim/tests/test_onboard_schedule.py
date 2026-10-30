import json
from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.ccsds import crc16_ccitt
from thrax.sim.housekeeping import SafeReason, ScheduleState
from thrax.sim.onboard.schedule import CAPACITY, decode_insert
from thrax.sim.onboard.software import FailureReason, HousekeepingDue, OnboardSoftware
from thrax.sim.onboard.telecommand import decode_tc_frame
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.tests.onboard import onboard_software
from thrax.sim.tests.recorded_commands import SET_MODE_NOMINAL, SET_MODE_SAFE
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME, recorded_packet, with_packet
from thrax.sim.tests.recorded_schedule import (
    INNER_START,
    SCHEDULE_DELETE_PING,
    SCHEDULE_DISABLE,
    SCHEDULE_ENABLE,
    SCHEDULE_LIST,
    TIME_TAGGED_HK_INTERVAL_10_S,
    TIME_TAGGED_PING,
    TIME_TAGGED_PING_AT,
    TIME_TAGGED_TX_OFF,
    TIME_TAGGED_TX_OFF_AT,
    WRAPPER_START,
)

AT = datetime(2026, 10, 29, 13, 56, 12, tzinfo=UTC)
WRAPPER_REQUEST_ID = TIME_TAGGED_PING[WRAPPER_START : WRAPPER_START + 4]


def reports(software: OnboardSoftware) -> list[tuple[int, int, bytes]]:
    return [
        (report.service, report.subtype, report.source_data)
        for report in software.take_reports(10_000)
    ]


def inserted(frame: bytes, at: datetime = AT) -> tuple[OnboardSoftware, list]:
    software = onboard_software()
    software.receive(frame, at)
    return software, reports(software)


def with_wrapper(frame: bytes, application_data: bytes) -> bytes:
    """Return `frame` with the insert's application data replaced, every length and CRC valid."""
    header = bytearray(frame[WRAPPER_START : WRAPPER_START + 11])
    header[4:6] = (len(application_data) + 11 + 2 - 7).to_bytes(2)
    return with_packet(frame, bytes(header) + application_data + b"\0\0")


def test_the_recorded_insert_carries_n_the_release_time_and_the_command():
    command = decode_tc_frame(TIME_TAGGED_TX_OFF)
    entry = decode_insert(command.application_data)

    assert (command.service, command.subtype) == (11, 4)
    assert entry.release_utc == TIME_TAGGED_TX_OFF_AT
    assert entry.packet == TIME_TAGGED_TX_OFF[INNER_START:-4]
    assert (entry.apid, entry.sequence_count) == (100, 14)


def test_an_insert_is_stored_and_answered_under_the_wrapper_request_id():
    software, sent = inserted(TIME_TAGGED_PING)

    assert sent == [(1, 1, WRAPPER_REQUEST_ID), (1, 7, WRAPPER_REQUEST_ID)]
    [entry] = software.state.schedule
    assert entry.release_utc == TIME_TAGGED_PING_AT
    assert entry.packet == TIME_TAGGED_PING[INNER_START:-4]


def test_entries_are_kept_soonest_first():
    software = onboard_software()
    for frame in (TIME_TAGGED_HK_INTERVAL_10_S, TIME_TAGGED_PING, TIME_TAGGED_TX_OFF):
        software.receive(frame, AT)

    times = [entry.release_utc for entry in software.state.schedule]
    assert times == sorted(times)


def test_an_insert_counts_as_ground_contact_for_the_watchdog():
    software, _ = inserted(TIME_TAGGED_PING)

    assert software.state.last_valid_command == AT


def refusal(frame: bytes, at: datetime = AT, software: OnboardSoftware | None = None) -> int:
    software = software or onboard_software()
    software.receive(frame, at)
    [(service, subtype, data)] = reports(software)
    assert (service, subtype, data[:4]) == (1, 2, frame[WRAPPER_START : WRAPPER_START + 4])
    return data[4]


def test_an_insert_for_a_time_already_past_is_refused():
    assert refusal(TIME_TAGGED_PING, at=TIME_TAGGED_PING_AT) == FailureReason.RELEASE_TIME_PASSED


def test_an_insert_into_a_full_schedule_is_refused():
    software = onboard_software()
    data = decode_tc_frame(TIME_TAGGED_PING).application_data
    for second in range(CAPACITY):
        time = (int.from_bytes(data[1:5]) + second).to_bytes(4)
        software.receive(with_wrapper(TIME_TAGGED_PING, data[:1] + time + data[5:]), AT)
    reports(software)

    assert refusal(TIME_TAGGED_TX_OFF, software=software) == FailureReason.SCHEDULE_FULL


def test_an_insert_whose_command_is_unknown_is_refused():
    data = bytearray(decode_tc_frame(TIME_TAGGED_PING).application_data)
    data[7 + 8] = 99  # the inner PING's subtype
    frame = with_wrapper(TIME_TAGGED_PING, inner_crc_fixed(bytes(data)))

    assert refusal(frame) == FailureReason.UNKNOWN_COMMAND


def test_an_insert_whose_argument_is_out_of_range_is_refused():
    data = bytearray(decode_tc_frame(TIME_TAGGED_HK_INTERVAL_10_S).application_data)
    data[-3] = 61  # the interval's low octet, before the inner CRC
    frame = with_wrapper(TIME_TAGGED_HK_INTERVAL_10_S, inner_crc_fixed(bytes(data)))

    assert refusal(frame) == FailureReason.ARGUMENT_OUT_OF_RANGE


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"\x01\x00", id="too short for a time"),
        pytest.param(b"\x02" + bytes(6), id="two entries at once"),
        pytest.param(b"\x01" + bytes(6) + b"\x18\x64", id="no whole Command inside"),
    ],
)
def test_an_insert_that_doesnt_decode_is_refused(data):
    assert refusal(with_wrapper(TIME_TAGGED_PING, data)) == FailureReason.ARGUMENT_OUT_OF_RANGE


def test_an_insert_whose_inner_crc_is_wrong_is_refused():
    data = bytearray(decode_tc_frame(TIME_TAGGED_PING).application_data)
    data[-1] ^= 0xFF

    assert refusal(with_wrapper(TIME_TAGGED_PING, bytes(data))) == (
        FailureReason.ARGUMENT_OUT_OF_RANGE
    )


def test_a_time_tagged_insert_cant_be_time_tagged_again():
    insert = TIME_TAGGED_PING[WRAPPER_START:-2]
    data = decode_tc_frame(TIME_TAGGED_PING).application_data[:7] + insert

    assert refusal(with_wrapper(TIME_TAGGED_PING, data)) == FailureReason.TIME_TAGGED_AGAIN


def test_a_command_refused_only_in_safe_mode_can_still_be_stored_in_it():
    software = onboard_software()
    software.enter_safe_mode(SafeReason.COMMANDED, AT - timedelta(minutes=1))
    software.receive(TIME_TAGGED_TX_OFF, AT)

    assert [subtype for _, subtype, _ in reports(software)] == [1, 7]
    assert len(software.state.schedule) == 1


def with_byte(data: bytes, index: int, value: int) -> bytes:
    changed = bytearray(data)
    changed[index] = value
    return bytes(changed)


def inner_crc_fixed(application_data: bytes) -> bytes:
    """Return the insert's application data with the inner packet's CRC made valid again."""
    inner = application_data[7:-2]
    return application_data[:7] + inner + crc16_ccitt(inner).to_bytes(2)


class Charged:
    """Sensor readings with the battery well charged, so nothing but the schedule acts."""

    state_of_charge_pct = 80.0
    battery_voltage_v = 15.6
    battery_current_a = 0.1
    solar_input_w = 12.0
    solar_array_current_a = 0.8
    bus_load_w = 15.5


PING_REQUEST_ID = TIME_TAGGED_PING[INNER_START : INNER_START + 4]
TX_OFF_REQUEST_ID = TIME_TAGGED_TX_OFF[INNER_START : INNER_START + 4]


def stored(*frames: bytes) -> OnboardSoftware:
    software = onboard_software()
    for frame in frames:
        software.receive(frame, AT)
    reports(software)
    return software


def held(software: OnboardSoftware) -> list[tuple[int, int, bytes, datetime]]:
    return [
        (report.service, report.subtype, report.source_data, report.utc)
        for report in software.state.held_reports
    ]


def test_an_entry_runs_at_its_release_time_and_is_gone():
    software = stored(TIME_TAGGED_PING)

    software.tick(TIME_TAGGED_PING_AT - timedelta(seconds=1), Charged())
    assert len(software.state.schedule) == 1
    software.tick(TIME_TAGGED_PING_AT, Charged())

    assert software.state.schedule == ()
    assert held(software) == [
        (1, 1, PING_REQUEST_ID, TIME_TAGGED_PING_AT),
        (17, 2, b"", TIME_TAGGED_PING_AT),
        (1, 7, PING_REQUEST_ID, TIME_TAGGED_PING_AT),
    ]


def test_entries_due_together_run_in_time_order_each_at_its_own_time():
    software = stored(TIME_TAGGED_TX_OFF, TIME_TAGGED_PING)

    software.tick(TIME_TAGGED_TX_OFF_AT + timedelta(minutes=1), Charged())

    assert [(subtype, at) for _, subtype, _, at in held(software) if subtype == 7] == [
        (7, TIME_TAGGED_PING_AT),
        (7, TIME_TAGGED_TX_OFF_AT),
    ]
    assert not software.transmitter_on


def test_held_reports_go_down_only_after_the_next_command_behind_its_own_reports():
    software = stored(TIME_TAGGED_PING)
    software.tick(TIME_TAGGED_PING_AT, Charged())
    assert reports(software) == []

    later = TIME_TAGGED_PING_AT + timedelta(hours=1)
    software.receive(RECORDED_PING_FRAME, later)

    sent = reports(software)
    assert [(service, subtype) for service, subtype, _ in sent] == [
        (1, 1),
        (17, 2),
        (1, 7),
        (1, 1),
        (17, 2),
        (1, 7),
    ]
    assert [data for _, subtype, data in sent if subtype == 7] == [
        RECORDED_PING_FRAME[5:9],
        PING_REQUEST_ID,
    ]
    assert software.state.held_reports == ()


def test_a_refused_command_doesnt_release_the_held_reports():
    software = stored(TIME_TAGGED_PING)
    software.tick(TIME_TAGGED_PING_AT, Charged())

    software.receive(
        with_packet(RECORDED_PING_FRAME, with_byte(recorded_packet(), 8, 99)), TIME_TAGGED_PING_AT
    )

    assert [subtype for _, subtype, _ in reports(software)] == [2]
    assert len(software.state.held_reports) == 3


@pytest.mark.parametrize("enter", ["commanded", "low charge", "watchdog"])
def test_safe_mode_suspends_the_schedule_and_an_entry_due_in_it_is_skipped(enter):
    software = stored(TIME_TAGGED_TX_OFF)
    if enter == "commanded":
        software.receive(SET_MODE_SAFE, AT)
    elif enter == "low charge":
        software.check_safe_mode(AT, 19.0)
    else:
        software.check_safe_mode(AT + timedelta(hours=48), 80.0)
    reports(software)
    assert software.state.schedule_state is ScheduleState.SUSPENDED

    software.tick(TIME_TAGGED_TX_OFF_AT, Charged())

    assert software.state.schedule == ()
    assert held(software) == [
        (
            1,
            4,
            TX_OFF_REQUEST_ID + bytes([FailureReason.SKIPPED_SUSPENDED]),
            TIME_TAGGED_TX_OFF_AT,
        ),
    ]
    assert software.transmitter_on


def test_the_schedule_stays_suspended_after_nominal_until_enabled():
    software = stored()
    software.receive(SET_MODE_SAFE, AT)
    software.receive(SET_MODE_NOMINAL, AT)
    assert software.state.schedule_state is ScheduleState.SUSPENDED

    software.receive(SCHEDULE_ENABLE, AT)

    assert software.state.schedule_state is ScheduleState.ENABLED


def test_enable_is_refused_in_safe_mode():
    software = stored()
    software.receive(SET_MODE_SAFE, AT)
    reports(software)

    software.receive(SCHEDULE_ENABLE, AT)

    [(_, subtype, data)] = reports(software)
    assert (subtype, data[4]) == (2, FailureReason.NOT_ALLOWED_IN_SAFE_MODE)
    assert software.state.schedule_state is ScheduleState.SUSPENDED


def test_a_disabled_schedule_skips_its_entries_and_stays_disabled_after_safe_mode():
    software = stored(TIME_TAGGED_PING)
    software.receive(SCHEDULE_DISABLE, AT)
    software.tick(TIME_TAGGED_PING_AT, Charged())
    assert held(software) == [
        (1, 4, PING_REQUEST_ID + bytes([FailureReason.SKIPPED_DISABLED]), TIME_TAGGED_PING_AT)
    ]

    software.receive(SET_MODE_SAFE, AT)
    software.receive(SCHEDULE_DISABLE, AT)
    software.receive(SET_MODE_NOMINAL, AT)

    assert software.state.schedule_state is ScheduleState.DISABLED


def test_housekeeping_carries_the_schedule_state():
    software = stored()
    software.receive(SET_MODE_SAFE, AT)
    software.tick(AT.replace(second=10), Charged())

    [due] = [
        packet for packet in software.take_packets(10_000) if isinstance(packet, HousekeepingDue)
    ]
    assert due.sample.schedule_state is ScheduleState.SUSPENDED


def test_a_run_isnt_ground_contact_for_the_watchdog():
    software = stored(TIME_TAGGED_PING)

    software.tick(TIME_TAGGED_PING_AT, Charged())

    assert software.state.last_valid_command == AT


def test_the_list_report_names_each_entry_by_its_time_and_request_id():
    software = stored(TIME_TAGGED_TX_OFF, TIME_TAGGED_PING)

    software.receive(SCHEDULE_LIST, AT)

    [report] = [r for r in software.take_reports(10_000) if r.service == 11]
    assert report.subtype == 13
    assert report.source_data == bytes.fromhex(
        "02"
        "6ae389a0 0000 0000 0064 000c"  # PING at 18:00:00, sequence count 12
        "6ae38bf8 8000 0000 0064 000e"  # TX OFF at 18:10:00.5, sequence count 14
    )


def test_an_empty_schedule_lists_no_entries():
    software = onboard_software()
    software.receive(SCHEDULE_LIST, AT)

    assert [r.source_data for r in software.take_reports(10_000) if r.service == 11] == [b"\0"]


def test_delete_takes_out_the_entry_its_request_id_names():
    software = stored(TIME_TAGGED_PING, TIME_TAGGED_TX_OFF)

    software.receive(SCHEDULE_DELETE_PING, AT)

    assert [subtype for _, subtype, _ in reports(software)] == [1, 7]
    assert [entry.sequence_count for entry in software.state.schedule] == [14]


def test_deleting_an_entry_that_isnt_there_fails():
    software = stored(TIME_TAGGED_TX_OFF)

    software.receive(SCHEDULE_DELETE_PING, AT)

    [(_, subtype, data)] = reports(software)
    assert (subtype, data[4]) == (2, FailureReason.NO_SUCH_ENTRY)
    assert len(software.state.schedule) == 1


def test_the_schedule_its_state_and_held_reports_are_saved_and_loaded_unchanged(tmp_path):
    software = stored(TIME_TAGGED_PING, TIME_TAGGED_TX_OFF)
    software.receive(SCHEDULE_DISABLE, AT)
    software.tick(TIME_TAGGED_PING_AT, Charged())
    store = OnboardStateStore(tmp_path)

    store.save(
        OnboardState(energy_wh=50.0, at=AT, frames_sent=3, packets_sent=9, software=software.state)
    )

    loaded = store.load_or_start_full(AT, full_energy_wh=99.0).software
    assert loaded == software.state
    assert len(loaded.schedule) == 1
    assert len(loaded.held_reports) == 1


def test_a_stage_9_state_file_loads_with_an_empty_enabled_schedule(tmp_path):
    store = OnboardStateStore(tmp_path)
    store.save(OnboardState(energy_wh=50.0, at=AT, frames_sent=3, packets_sent=9))
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    for key in ("schedule", "schedule_state", "held_reports"):
        del saved["software"][key]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(AT, full_energy_wh=99.0).software

    assert (loaded.schedule, loaded.schedule_state, loaded.held_reports) == (
        (),
        ScheduleState.ENABLED,
        (),
    )
