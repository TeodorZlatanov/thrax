"""Idle S-band Frames: while the transmitter is on, BALKAN-2-SIM keeps its S-band link full."""

from datetime import UTC, datetime, timedelta

from thrax.sim.ccsds import CFDP_APID, IDLE_APID, SBAND_CHANNEL, SBAND_FRAME_LENGTH
from thrax.sim.downlink import SBAND_FRAMES_PER_SECOND
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.payload import Bands, ImageRecord
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.tests.flight import NOW, Flight, pointed

SMALL_IMAGE = ImageRecord(
    number=1,
    taken_at=datetime(2026, 11, 1, 14, tzinfo=UTC),
    bands=Bands.PAN,
    size_bytes=4_500,
    sight=None,
    body_rate_deg_s=0.0,
    pointing_error_deg=0.0,
    adcs_mode=AdcsMode.NADIR,
)


def channel_of(frame: bytes) -> int:
    return (int.from_bytes(frame[0:2]) >> 1) & 0b111


def first_apid(frame: bytes) -> int:
    """The APID of the first packet in the Frame's data field, just after its 6-octet header."""
    return int.from_bytes(frame[6:8]) & 0x7FF


def master_count(frame: bytes) -> int:
    return frame[2]


def test_with_s_band_on_and_nothing_to_send_each_second_is_224_idle_frames(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState(sband_on_since=NOW))

    flight.fly(1)
    first = flight.downlink.sband_frames
    flight.fly(1)
    second = flight.downlink.sband_frames

    assert len(first) == len(second) == SBAND_FRAMES_PER_SECOND
    assert {len(frame) for frame in first} == {SBAND_FRAME_LENGTH}
    assert {channel_of(frame) for frame in first} == {SBAND_CHANNEL}
    assert {first_apid(frame) for frame in first} == {IDLE_APID}
    # Counted on, Frame after Frame, across the seconds, modulo 256.
    counts = [master_count(frame) for frame in first + second]
    assert counts == [(counts[0] + step) % 256 for step in range(len(counts))]


def test_a_file_downlinks_pdus_go_first_and_idle_frames_fill_the_rest(tmp_path):
    flight = Flight(
        tmp_path,
        pointed(AdcsMode.NADIR),
        SoftwareState(
            sband_on_since=NOW,
            payload_store=(SMALL_IMAGE,),
            next_image_number=2,
            downlink_queue=(1,),
        ),
    )

    flight.fly(1)

    apids = [first_apid(frame) for frame in flight.downlink.sband_frames]
    sent = apids.count(CFDP_APID)
    assert len(apids) == SBAND_FRAMES_PER_SECOND
    # The Metadata PDU, five File Data PDUs and the EOF.
    assert sent == 7
    assert apids == [CFDP_APID] * sent + [IDLE_APID] * (SBAND_FRAMES_PER_SECOND - sent)


def test_with_s_band_off_no_s_band_frame_is_sent(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState())

    flight.fly(1)

    assert flight.downlink.sband_frames == []


def test_unheard_between_passes_no_frame_is_built(tmp_path):
    flight = Flight(tmp_path, pointed(AdcsMode.NADIR), SoftwareState(sband_on_since=NOW))

    flight.downlink.transmit(NOW + timedelta(seconds=1), sband_heard=False)

    assert flight.downlink.sband_frames == []
