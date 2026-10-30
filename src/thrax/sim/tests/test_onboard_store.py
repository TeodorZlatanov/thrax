from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from thrax.sim.housekeeping import OnboardMode, TransmitterState
from thrax.sim.onboard.software import FailureReason, HousekeepingDue, OnboardSoftware, Report
from thrax.sim.onboard.store import STORE_CAPACITY
from thrax.sim.tests.onboard import Charged, onboard_software
from thrax.sim.tests.recorded_commands import HK_OFF, SET_MODE_SAFE, TX_OFF
from thrax.sim.tests.recorded_ping import CRC_LENGTH, FRAME_HEADER_LENGTH, with_packet
from thrax.sim.tests.recorded_store import (
    CLEAR_STORE,
    DUMP,
    DUMP_FROM,
    DUMP_REVERSED,
    DUMP_TO,
    SPAN_START,
)

DUMP_REQUEST_ID = DUMP[FRAME_HEADER_LENGTH : FRAME_HEADER_LENGTH + 4]
REVERSED_REQUEST_ID = DUMP_REVERSED[FRAME_HEADER_LENGTH : FRAME_HEADER_LENGTH + 4]
MINUTE = timedelta(minutes=1)


def reports(software: OnboardSoftware) -> list[tuple[int, int, bytes]]:
    return [
        (report.service, report.subtype, report.source_data)
        for report in software.take_reports(10_000)
    ]


def recording(start: datetime, end: datetime) -> OnboardSoftware:
    """An Onboard Software that has recorded every whole minute from `start` to `end`."""
    software = onboard_software()
    moment = start
    while moment <= end:
        software.tick(moment, Charged())
        moment += MINUTE
    return software


def store_times(software: OnboardSoftware) -> list[datetime]:
    return [recorded.onboard_time for recorded in software.state.store]


def dumped_times(software: OnboardSoftware) -> list[datetime]:
    return [sample.onboard_time for sample in software.take_dumped(1_000_000, most=1_000_000)]


def test_a_sample_is_recorded_on_each_whole_minute_and_not_between():
    software = onboard_software()

    for second in (0, 30, 59, 60, 61, 120):
        software.tick(DUMP_FROM + timedelta(seconds=second), Charged())

    assert store_times(software) == [DUMP_FROM, DUMP_FROM + MINUTE, DUMP_FROM + 2 * MINUTE]


@pytest.mark.parametrize(
    ("command", "mode", "transmitter", "housekeeping_on"),
    [
        (SET_MODE_SAFE, OnboardMode.SAFE, TransmitterState.ON, True),
        (TX_OFF, OnboardMode.NOMINAL, TransmitterState.OFF, True),
        (HK_OFF, OnboardMode.NOMINAL, TransmitterState.ON, False),
    ],
)
def test_recording_goes_on_in_safe_mode_with_the_transmitter_off_and_with_housekeeping_off(
    command, mode, transmitter, housekeeping_on
):
    software = onboard_software()
    software.receive(command, DUMP_FROM - MINUTE / 2)

    software.tick(DUMP_FROM, Charged())

    assert software.state.housekeeping_on is housekeeping_on
    [recorded] = software.state.store
    assert (recorded.onboard_time, recorded.sample.mode, recorded.sample.transmitter) == (
        DUMP_FROM,
        mode,
        transmitter,
    )


def test_a_full_store_drops_its_oldest_sample():
    software = recording(DUMP_FROM, DUMP_FROM + MINUTE)
    oldest, newest = software.state.store
    full = (oldest, *[newest] * (STORE_CAPACITY - 1))
    software = onboard_software(replace(software.state, store=full))

    software.tick(DUMP_FROM + 2 * MINUTE, Charged())

    assert len(software.state.store) == STORE_CAPACITY
    assert software.state.store[0] == newest
    assert software.state.store[-1].onboard_time == DUMP_FROM + 2 * MINUTE


def test_a_recorded_sample_keeps_what_housekeeping_would_have_said_then():
    software = recording(DUMP_FROM, DUMP_FROM)

    [recorded] = software.state.store

    assert recorded.sample.state_of_charge_pct == pytest.approx(Charged.state_of_charge_pct)
    assert recorded.sample.bus_load_w == pytest.approx(Charged.bus_load_w)


def test_a_dump_completes_at_once_and_queues_its_span_oldest_first():
    software = recording(DUMP_FROM - 2 * MINUTE, DUMP_TO + 2 * MINUTE)

    software.receive(DUMP, DUMP_TO + 3 * MINUTE)

    assert reports(software) == [(1, 1, DUMP_REQUEST_ID), (1, 7, DUMP_REQUEST_ID)]
    expected = [DUMP_FROM + minute * MINUTE for minute in range(391)]
    assert dumped_times(software) == expected


def test_a_dump_deletes_nothing_from_the_store():
    software = recording(DUMP_FROM, DUMP_FROM + 5 * MINUTE)
    before = software.state.store

    software.receive(DUMP, DUMP_TO)
    dumped_times(software)

    assert software.state.store == before


def test_dumped_packets_go_three_at_most_at_a_time():
    software = recording(DUMP_FROM, DUMP_FROM + 5 * MINUTE)
    software.receive(DUMP, DUMP_TO)

    first = software.take_dumped(10_000, most=3)
    second = software.take_dumped(10_000, most=3)

    assert [sample.onboard_time for sample in first + second] == [
        DUMP_FROM + minute * MINUTE for minute in range(6)
    ]
    assert software.take_dumped(10_000, most=3) == []


def test_a_new_dump_replaces_what_the_last_one_had_not_sent():
    software = recording(DUMP_FROM, DUMP_FROM + 5 * MINUTE)
    software.receive(DUMP, DUMP_TO)
    software.take_dumped(10_000, most=3)

    software.receive(DUMP, DUMP_TO)

    assert dumped_times(software)[0] == DUMP_FROM


def test_a_span_that_ends_before_it_starts_is_refused():
    software = recording(DUMP_FROM, DUMP_FROM + 5 * MINUTE)

    software.receive(DUMP_REVERSED, DUMP_TO)

    assert reports(software) == [(1, 2, REVERSED_REQUEST_ID + bytes([FailureReason.SPAN_REVERSED]))]
    assert dumped_times(software) == []


def test_a_span_with_nothing_recorded_is_refused():
    software = recording(DUMP_TO + MINUTE, DUMP_TO + 5 * MINUTE)

    software.receive(DUMP, DUMP_TO + 6 * MINUTE)

    assert reports(software) == [(1, 2, DUMP_REQUEST_ID + bytes([FailureReason.NOTHING_RECORDED]))]


def test_a_dump_of_another_packet_store_is_refused():
    packet = bytearray(DUMP[FRAME_HEADER_LENGTH:-CRC_LENGTH])
    packet[SPAN_START - FRAME_HEADER_LENGTH - 1] = 2
    software = recording(DUMP_FROM, DUMP_FROM + 5 * MINUTE)

    software.receive(with_packet(DUMP, bytes(packet)), DUMP_TO)

    assert reports(software) == [
        (1, 2, DUMP_REQUEST_ID + bytes([FailureReason.ARGUMENT_OUT_OF_RANGE]))
    ]


def test_housekeeping_says_how_many_samples_the_store_holds():
    software = recording(DUMP_FROM, DUMP_FROM + 4 * MINUTE)

    software.tick(DUMP_FROM + 4 * MINUTE + timedelta(seconds=1), Charged())

    [housekeeping] = software.take_packets(10_000)
    assert isinstance(housekeeping, HousekeepingDue)
    assert housekeeping.sample.store_count == 5


def test_clear_store_empties_the_store_and_housekeeping_says_so():
    software = recording(DUMP_FROM, DUMP_FROM + 4 * MINUTE)
    clear_request_id = CLEAR_STORE[FRAME_HEADER_LENGTH : FRAME_HEADER_LENGTH + 4]

    software.receive(CLEAR_STORE, DUMP_FROM + 4 * MINUTE)
    software.tick(DUMP_FROM + 4 * MINUTE + timedelta(seconds=1), Charged())

    assert software.state.store == ()
    housekeeping, *verification = software.take_packets(10_000)
    assert isinstance(housekeeping, HousekeepingDue)
    assert housekeeping.sample.store_count == 0
    assert [
        (report.subtype, report.source_data)
        for report in verification
        if isinstance(report, Report)
    ] == [
        (1, clear_request_id),
        (7, clear_request_id),
    ]


def test_clear_store_loses_what_a_running_dump_had_not_sent():
    software = recording(DUMP_FROM, DUMP_FROM + 5 * MINUTE)
    software.receive(DUMP, DUMP_TO)

    software.receive(CLEAR_STORE, DUMP_TO)

    assert dumped_times(software) == []
