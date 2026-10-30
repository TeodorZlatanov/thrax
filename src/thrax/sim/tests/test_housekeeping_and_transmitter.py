from datetime import UTC, datetime, timedelta

from thrax.sim.housekeeping import TransmitterState
from thrax.sim.onboard.software import FailureReason, HousekeepingDue, OnboardSoftware, Report
from thrax.sim.tests.onboard import AtRest, onboard_software
from thrax.sim.tests.recorded_commands import (
    HK_INTERVAL_10_S,
    HK_OFF,
    HK_ON,
    SET_MODE_SAFE,
    TX_OFF,
    TX_ON,
)
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME, with_packet

START = datetime(2026, 10, 29, 14, 0, 0, tzinfo=UTC)


class Sensors(AtRest):
    state_of_charge_pct = 87.0
    battery_voltage_v = 15.9
    battery_current_a = -0.9
    solar_input_w = 0.0
    solar_array_current_a = 0.0
    bus_load_w = 15.5


def second(software: OnboardSoftware, utc: datetime) -> list[tuple[int, int]]:
    """One second of the downlink: tick, then what goes down, as (service, subtype)."""
    software.tick(utc, Sensors())
    if not software.transmitter_on:
        return []
    kinds = []
    for packet in software.take_packets(10_000):
        if isinstance(packet, HousekeepingDue):
            kinds.append((3, 25))
        elif isinstance(packet, Report):
            kinds.append((packet.service, packet.subtype))
    return kinds


def failure_reason(software: OnboardSoftware) -> int | None:
    failed = [r for r in software.take_reports(10_000) if (r.service, r.subtype) == (1, 2)]
    return failed[0].source_data[-1] if failed else None


def test_housekeeping_off_stops_it_and_on_brings_it_back():
    software = onboard_software()
    software.receive(HK_OFF, START)
    software.take_reports(10_000)

    assert second(software, START) == []
    software.receive(HK_ON, START)
    assert second(software, START + timedelta(seconds=1)) == [(3, 25), (1, 1), (1, 7)]


def test_the_interval_puts_housekeeping_on_whole_multiples_of_it():
    software = onboard_software()
    software.receive(HK_INTERVAL_10_S, START)
    software.take_reports(10_000)

    sent = [s for s in range(25) if second(software, START + timedelta(seconds=s))]

    assert sent == [0, 10, 20]
    assert software.state.interval_s == 10


def test_an_interval_out_of_range_fails_as_out_of_range():
    software = onboard_software()
    packet = bytearray(HK_INTERVAL_10_S[5:-2])
    packet[12] = 61

    software.receive(with_packet(HK_INTERVAL_10_S, bytes(packet)), START)

    assert failure_reason(software) == FailureReason.ARGUMENT_OUT_OF_RANGE
    assert software.state.interval_s == 1


def test_tx_off_sends_its_completion_then_nothing_until_tx_on():
    software = onboard_software()
    software.receive(TX_OFF, START)

    # The completion goes down, with Housekeeping saying the transmitter is now off.
    software.tick(START, Sensors())
    last = software.take_packets(10_000)
    assert [type(p).__name__ for p in last] == ["HousekeepingDue", "Report", "Report"]
    housekeeping = last[0]
    assert isinstance(housekeeping, HousekeepingDue)
    assert housekeeping.sample.transmitter is TransmitterState.OFF
    assert not software.transmitter_on

    # Commands still arrive; their reports wait.
    software.receive(RECORDED_PING_FRAME, START + timedelta(seconds=2))
    assert second(software, START + timedelta(seconds=3)) == []
    software.receive(TX_ON, START + timedelta(seconds=4))
    assert software.transmitter_on
    assert second(software, START + timedelta(seconds=5)) == [
        (3, 25),
        (1, 1),
        (17, 2),
        (1, 7),
        (1, 1),
        (1, 7),
    ]


def test_safe_mode_refuses_tx_off_housekeeping_off_and_the_interval():
    for command in (TX_OFF, HK_OFF, HK_INTERVAL_10_S):
        software = onboard_software()
        software.receive(SET_MODE_SAFE, START)
        software.take_reports(10_000)

        software.receive(command, START)

        assert failure_reason(software) == FailureReason.NOT_ALLOWED_IN_SAFE_MODE
        assert software.transmitter_on
        assert software.state.housekeeping_on
        assert software.state.interval_s == 10


def test_safe_mode_switches_the_transmitter_back_on():
    software = onboard_software()
    software.receive(TX_OFF, START)
    software.tick(START, Sensors())
    software.take_packets(10_000)

    software.check_safe_mode(START + timedelta(seconds=1), 19.0)

    assert software.transmitter_on
