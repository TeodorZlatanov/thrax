from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.ccsds import crc16_ccitt
from thrax.sim.downlink import loads_of
from thrax.sim.housekeeping import TransmitterState
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.cfdp import FINISHED_DIRECTIVE
from thrax.sim.onboard.payload import Bands, ImageRecord
from thrax.sim.onboard.software import (
    FailureReason,
    HousekeepingDue,
    OnboardSoftware,
    SoftwareState,
)
from thrax.sim.power import Loads, PowerFigures
from thrax.sim.tests.onboard import Charged, onboard_software
from thrax.sim.tests.recorded_commands import SET_MODE_SAFE
from thrax.sim.tests.recorded_payload import PAYLOAD_DELETE_1
from thrax.sim.tests.recorded_sband import (
    FS_DOWNLINK_1,
    FS_DOWNLINK_42,
    SBAND_TX_OFF,
    SBAND_TX_ON,
    TIME_TAGGED_SBAND_TX_ON,
    TIME_TAGGED_SBAND_TX_ON_AT,
)
from thrax.spacecraft_model.figures import load_spacecraft_model

AT = datetime(2026, 11, 1, 14, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def refusal(software: OnboardSoftware) -> int | None:
    failures = [
        report.source_data[-1] for report in software.take_reports(10_000) if report.subtype == 2
    ]
    return failures[0] if failures else None


def housekeeping(software: OnboardSoftware, at: datetime):
    software.tick(at, Charged())
    [sample] = [each for each in software.take_packets(10_000) if isinstance(each, HousekeepingDue)]
    return sample.sample


def test_sband_tx_on_and_off_switch_the_transmitter_and_housekeeping_shows_it():
    software = onboard_software()

    software.receive(SBAND_TX_ON, AT)
    on = (
        software.sband_on,
        loads_of(software).sband_on,
        housekeeping(software, AT).sband_transmitter,
    )
    software.receive(SBAND_TX_OFF, AT + MINUTE)
    off = (software.sband_on, housekeeping(software, AT + MINUTE).sband_transmitter)

    assert on == (True, True, TransmitterState.ON)
    assert off == (False, TransmitterState.OFF)


def test_the_transmitter_switches_itself_off_15_minutes_after_on():
    software = onboard_software()
    software.receive(SBAND_TX_ON, AT)

    software.tick(AT + 15 * MINUTE - timedelta(seconds=1), Charged())
    still_on = software.sband_on
    software.tick(AT + 15 * MINUTE, Charged())

    assert (still_on, software.sband_on) == (True, False)


def test_on_again_starts_the_timeout_again():
    software = onboard_software()
    software.receive(SBAND_TX_ON, AT)
    software.receive(SBAND_TX_ON, AT + 10 * MINUTE)

    software.tick(AT + 20 * MINUTE, Charged())

    assert software.sband_on


def test_a_time_tagged_on_runs_at_its_time():
    software = onboard_software()
    software.receive(TIME_TAGGED_SBAND_TX_ON, TIME_TAGGED_SBAND_TX_ON_AT - timedelta(hours=1))

    software.tick(TIME_TAGGED_SBAND_TX_ON_AT - timedelta(seconds=1), Charged())
    before = software.sband_on
    software.tick(TIME_TAGGED_SBAND_TX_ON_AT, Charged())

    assert (before, software.sband_on) == (False, True)


def test_safe_mode_switches_it_off_and_refuses_on():
    software = onboard_software()
    software.receive(SBAND_TX_ON, AT)
    software.take_reports(10_000)

    software.receive(SET_MODE_SAFE, AT + MINUTE)
    software.take_reports(10_000)
    off = software.sband_on
    software.receive(SBAND_TX_ON, AT + 2 * MINUTE)

    assert off is False
    assert refusal(software) == FailureReason.NOT_ALLOWED_IN_SAFE_MODE


@pytest.fixture
def figures() -> PowerFigures:
    return PowerFigures.from_model(load_spacecraft_model().power)


def test_while_on_the_bus_load_is_8_w_higher(figures):
    idle = Loads(platform_safe=False, transmitter_on=False)

    rise = figures.load_w(replace(idle, sband_on=True)) - figures.load_w(idle)

    assert rise == pytest.approx(8.0)


def test_fs_downlink_sends_its_image_only_while_the_transmitter_is_on():
    software = with_image()
    software.receive(FS_DOWNLINK_1, AT)
    software.tick(AT, Charged())

    off = software.take_sband_pdus(10, AT)
    software.receive(SBAND_TX_ON, AT)
    on = software.take_sband_pdus(3, AT)

    assert off == []
    assert [pdu[12] for pdu in on[:1]] == [0x07]
    assert len(on) == 3


def test_fs_downlink_of_an_image_not_onboard_is_refused():
    software = with_image()

    software.receive(FS_DOWNLINK_42, AT)

    assert refusal(software) == FailureReason.NO_SUCH_IMAGE


def test_a_cfdp_pdu_from_the_ground_gets_no_report():
    software = with_image()
    software.receive(FS_DOWNLINK_1, AT)
    software.tick(AT, Charged())
    software.take_reports(10_000)

    software.receive(ground_frame(finished_of(1)), AT)

    assert software.take_reports(10_000) == []


def with_image() -> OnboardSoftware:
    image = ImageRecord(
        number=1,
        taken_at=AT,
        bands=Bands.PAN,
        size_bytes=25_000_000,
        sight=None,
        body_rate_deg_s=0.0,
        pointing_error_deg=0.0,
        adcs_mode=AdcsMode.NADIR,
    )
    return onboard_software(SoftwareState(payload_store=(image,), next_image_number=2))


def finished_of(transaction: int) -> bytes:
    body = bytes([FINISHED_DIRECTIVE, 0x00])
    return (
        bytes([0x28])
        + len(body).to_bytes(2)
        + bytes.fromhex("13 0001")
        + (transaction.to_bytes(4) + bytes.fromhex("0002") + body)
    )


def ground_frame(pdu: bytes) -> bytes:
    """A TC Frame carrying a CFDP PDU, as Yamcs sends one up, CRCs and all."""
    packet = bytes.fromhex("17FD C000") + (len(pdu) + 2 - 1).to_bytes(2) + pdu
    packet += crc16_ccitt(packet).to_bytes(2)
    length = 5 + len(packet) + 2
    header = (0x20B2).to_bytes(2) + (length - 1).to_bytes(2) + bytes([0])
    frame = header + packet
    return frame + crc16_ccitt(frame).to_bytes(2)


def test_a_17th_waiting_fs_downlink_is_refused():
    software = with_image()
    for _ in range(17):
        software.receive(FS_DOWNLINK_1, AT)
    software.take_reports(10_000)

    software.receive(FS_DOWNLINK_1, AT)

    assert refusal(software) == FailureReason.DOWNLINK_QUEUE_FULL
    assert len(software.state.downlink_queue) == 16


def test_an_image_in_a_file_downlink_cant_be_deleted():
    software = with_image()
    software.receive(FS_DOWNLINK_1, AT)
    software.take_reports(10_000)

    software.receive(PAYLOAD_DELETE_1, AT)

    assert refusal(software) == FailureReason.IN_FILE_DOWNLINK
    assert len(software.state.payload_store) == 1
