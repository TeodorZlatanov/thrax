import struct
from datetime import UTC, datetime

import pytest

from thrax.sim.ccsds import crc16_ccitt, cuc_time
from thrax.sim.onboard.software import OUTBOX_SIZE, FailureReason, OnboardSoftware
from thrax.sim.onboard.telecommand import decode_tc_frame
from thrax.sim.tests.recorded_ping import (
    RECORDED_PING_FRAME,
    RECORDED_PING_SEQUENCE_COUNT,
    recorded_packet,
    with_frame_crc,
    with_packet,
)

LIVE_MISSION_START = datetime(2026, 5, 3, tzinfo=UTC)
AT = datetime(2026, 10, 29, 13, 56, 12, tzinfo=UTC)
PING_REQUEST_ID = RECORDED_PING_FRAME[5:9]


def reports_for(frame: bytes) -> list[tuple[int, int, bytes]]:
    software = OnboardSoftware(live_mission_start=LIVE_MISSION_START, transmit_power_dbm=30.0)
    software.receive(frame, AT)
    return [
        (report.service, report.subtype, report.source_data)
        for report in software.take_reports(10_000)
    ]


def with_byte(data: bytes, index: int, value: int) -> bytes:
    changed = bytearray(data)
    changed[index] = value
    return bytes(changed)


def test_the_recorded_frame_decodes_to_ping():
    command = decode_tc_frame(RECORDED_PING_FRAME)

    assert (command.service, command.subtype) == (17, 1)
    assert command.sequence_count == RECORDED_PING_SEQUENCE_COUNT
    assert command.ack_flags == 0b1111
    assert command.source_id == 0
    assert command.application_data == b""


def test_ping_is_accepted_answered_and_completed_in_that_order():
    assert reports_for(RECORDED_PING_FRAME) == [
        (1, 1, PING_REQUEST_ID),
        (17, 2, b""),
        (1, 7, PING_REQUEST_ID),
    ]


def test_the_request_id_names_the_commands_apid_and_sequence_count():
    first_word, second_word = struct.unpack(">HH", PING_REQUEST_ID)

    assert first_word & 0x7FF == 100
    assert second_word & 0x3FFF == RECORDED_PING_SEQUENCE_COUNT


def test_an_unknown_command_fails_acceptance_and_nothing_else():
    unknown = with_packet(RECORDED_PING_FRAME, with_byte(recorded_packet(), 8, 99))

    assert reports_for(unknown) == [
        (1, 2, PING_REQUEST_ID + bytes([FailureReason.UNKNOWN_COMMAND])),
    ]


@pytest.mark.parametrize(
    ("what", "frame"),
    [
        ("the Frame's CRC", with_byte(RECORDED_PING_FRAME, 19, RECORDED_PING_FRAME[19] ^ 1)),
        ("the packet's CRC", with_frame_crc(with_byte(RECORDED_PING_FRAME, 16, 0))),
        ("the spacecraft ID", with_frame_crc(with_byte(RECORDED_PING_FRAME, 1, 0xB3))),
        ("the virtual channel", with_frame_crc(with_byte(RECORDED_PING_FRAME, 2, 0x04))),
        ("the bypass flag", with_frame_crc(with_byte(RECORDED_PING_FRAME, 0, 0x00))),
        ("the control command flag", with_frame_crc(with_byte(RECORDED_PING_FRAME, 0, 0x30))),
        ("the Frame's length", with_frame_crc(with_byte(RECORDED_PING_FRAME, 3, 0x14))),
        ("a TM packet", with_packet(RECORDED_PING_FRAME, with_byte(recorded_packet(), 0, 0x08))),
        ("the APID", with_packet(RECORDED_PING_FRAME, with_byte(recorded_packet(), 1, 0x65))),
        (
            "the packet's length",
            with_packet(RECORDED_PING_FRAME, with_byte(recorded_packet(), 5, 0x07)),
        ),
        (
            "the PUS version",
            with_packet(RECORDED_PING_FRAME, with_byte(recorded_packet(), 6, 0x1F)),
        ),
        ("a cut Frame", RECORDED_PING_FRAME[:6]),
    ],
)
def test_a_frame_that_cant_be_trusted_is_dropped_with_no_report(what, frame):
    assert reports_for(frame) == [], what


def test_a_report_packet_carries_its_sequence_count_time_and_crc():
    software = OnboardSoftware(live_mission_start=LIVE_MISSION_START, transmit_power_dbm=30.0)
    software.receive(RECORDED_PING_FRAME, AT)
    accepted = software.take_reports(10_000)[0]

    packet = accepted.packet(sequence_count=4321)

    assert len(packet) == accepted.length == 25
    first_word, second_word, _ = struct.unpack(">HHH", packet[:6])
    assert first_word & 0x7FF == 100
    assert second_word & 0x3FFF == 4321
    assert packet[7:9] == bytes([1, 1])
    assert packet[13:19] == cuc_time(AT)
    assert packet[19:23] == PING_REQUEST_ID
    assert int.from_bytes(packet[-2:]) == crc16_ccitt(packet[:-2])


def test_reports_are_taken_oldest_first_while_they_fit():
    software = OnboardSoftware(live_mission_start=LIVE_MISSION_START, transmit_power_dbm=30.0)
    software.receive(RECORDED_PING_FRAME, AT)

    first = software.take_reports(25 + 21)
    rest = software.take_reports(10_000)

    assert [(r.service, r.subtype) for r in first] == [(1, 1), (17, 2)]
    assert [(r.service, r.subtype) for r in rest] == [(1, 7)]


def test_a_full_outbox_drops_the_oldest_report():
    software = OnboardSoftware(live_mission_start=LIVE_MISSION_START, transmit_power_dbm=30.0)
    for _ in range(OUTBOX_SIZE // 3 + 1):
        software.receive(RECORDED_PING_FRAME, AT)

    waiting = software.take_reports(1_000_000)

    assert len(waiting) == OUTBOX_SIZE
    # 22 PINGs make 66 reports; the oldest two, the first PING's acceptance and reply, are gone.
    assert (waiting[0].service, waiting[0].subtype) == (1, 7)
