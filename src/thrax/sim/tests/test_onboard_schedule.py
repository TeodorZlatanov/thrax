from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.ccsds import crc16_ccitt
from thrax.sim.housekeeping import SafeReason
from thrax.sim.onboard.schedule import CAPACITY, decode_insert
from thrax.sim.onboard.software import FailureReason, OnboardSoftware
from thrax.sim.onboard.telecommand import decode_tc_frame
from thrax.sim.tests.onboard import onboard_software
from thrax.sim.tests.recorded_ping import with_packet
from thrax.sim.tests.recorded_schedule import (
    INNER_START,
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


def inner_crc_fixed(application_data: bytes) -> bytes:
    """Return the insert's application data with the inner packet's CRC made valid again."""
    inner = application_data[7:-2]
    return application_data[:7] + inner + crc16_ccitt(inner).to_bytes(2)
