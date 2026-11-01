"""File Downlink by CFDP through the real Yamcs: `./manage.py test-yamcs`.

The test stands in for BALKAN-2-SIM and the Ground Station Emulator on the thrax-test instance. It
sends CFDP PDUs in S-band Frames to the instance's S-band link, catches the PDUs Yamcs's CFDP
service sends back in its TC Frames, and reads the received file from the instance's bucket.
"""

import contextlib
import os
import socket
import struct
import time
from collections.abc import Iterator
from datetime import UTC, datetime

import httpx2
import pytest

from thrax.sim.ccsds import (
    CFDP_APID,
    SBAND_CHANNEL,
    SBAND_FRAME_LENGTH,
    space_packet,
    tm_frame,
)
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.cfdp import (
    ACK_DIRECTIVE,
    FINISHED_DIRECTIVE,
    NAK_DIRECTIVE,
    SEGMENT_OCTETS,
    Received,
    end_of_file,
    file_data,
    finished_ack,
    image_bytes,
    metadata,
    modular_checksum,
    nak_segments,
    received,
)
from thrax.sim.onboard.payload import Bands, ImageRecord, file_name
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.tests.onboard import Charged, onboard_software
from thrax.sim.tests.recorded_ping import with_packet
from thrax.sim.tests.recorded_sband import FS_DOWNLINK_1, SBAND_TX_ON
from thrax.sim.tests.test_yamcs_commanding import COMMANDS_FROM_YAMCS

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
YAMCS_INSTANCE = "thrax-test"
SBAND_FRAMES = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10031)
BUCKET = "payload-test"
TRANSFERS_URL = f"{YAMCS_URL}/api/filetransfer/{YAMCS_INSTANCE}/cfdp/transfers"

# A TC Frame's header, then the CFDP packet's own header, before the PDU; the packet's CRC and the
# Frame's after it.
TC_FRAME_HEADER = 5
PACKET_HEADER = 6
CRC = 2


@pytest.fixture
def uplink() -> Iterator[socket.socket]:
    """Where the thrax-test instance's TC Frames arrive: here, the CFDP service's PDUs."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(COMMANDS_FROM_YAMCS)
        receiver.settimeout(5)
        yield receiver


@pytest.fixture
def transaction() -> int:
    """A transaction number no earlier run used."""
    return int(time.time() * 10) % (1 << 31)


class SbandDownlink:
    """BALKAN-2-SIM's S-band transmitter, one PDU a Frame."""

    def __init__(self) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._count = 0

    def send(self, pdu: bytes, *, apid: int = CFDP_APID) -> None:
        self._count += 1
        packet = space_packet(apid, self._count, pdu, secondary_header=False)
        frame = tm_frame(
            [packet],
            master_count=self._count,
            virtual_count=self._count,
            virtual_channel=SBAND_CHANNEL,
            frame_length=SBAND_FRAME_LENGTH,
        )
        self._socket.sendto(frame, SBAND_FRAMES)

    def send_idle(self) -> None:
        """Send a Frame with only the idle packet, as the transmitter does with nothing to say."""
        self._count += 1
        frame = tm_frame(
            [],
            master_count=self._count,
            virtual_count=self._count,
            virtual_channel=SBAND_CHANNEL,
            frame_length=SBAND_FRAME_LENGTH,
        )
        self._socket.sendto(frame, SBAND_FRAMES)

    def close(self) -> None:
        self._socket.close()


@pytest.fixture
def sband() -> Iterator[SbandDownlink]:
    downlink = SbandDownlink()
    yield downlink
    downlink.close()


def file_of(size: int, seed: int) -> bytes:
    return bytes((seed + index) % 251 for index in range(size))


def segments(content: bytes) -> list[tuple[int, bytes]]:
    return [
        (offset, content[offset : offset + SEGMENT_OCTETS])
        for offset in range(0, len(content), SEGMENT_OCTETS)
    ]


def from_ground(uplink: socket.socket, wanted: int, *, wait_s: float = 15) -> Received:
    """The next PDU of directive `wanted` the CFDP service sends up, skipping the rest."""
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        try:
            frame, _ = uplink.recvfrom(4096)
        except TimeoutError:
            continue
        packet = frame[TC_FRAME_HEADER:-CRC]
        if struct.unpack(">H", packet[:2])[0] & 0x7FF != CFDP_APID:
            continue
        pdu = received(packet[PACKET_HEADER:-CRC])
        if pdu.directive == wanted:
            return pdu
    raise AssertionError(f"No directive {wanted:#x} came up within {wait_s} s")


def transfer_of(transaction: int) -> dict:
    response = httpx2.get(TRANSFERS_URL, timeout=10)
    response.raise_for_status()
    [found] = [
        each
        for each in response.json().get("transfers", [])
        if int(each.get("transactionId", {}).get("sequenceNumber", -1)) == transaction
    ]
    return found


def state_once(transaction: int, wanted: str, *, wait_s: float = 40) -> dict:
    deadline = time.monotonic() + wait_s
    while True:
        transfer = transfer_of(transaction)
        if transfer["state"] == wanted or time.monotonic() > deadline:
            return transfer
        time.sleep(0.5)


def bucket_object(name: str) -> bytes:
    response = httpx2.get(f"{YAMCS_URL}/api/storage/buckets/{BUCKET}/objects/{name}", timeout=10)
    response.raise_for_status()
    return response.content


def test_a_file_with_a_gap_is_naked_filled_and_lands_whole_in_the_bucket(
    uplink, sband, transaction
):
    name = f"IMG-TEST-{transaction}"
    content = file_of(5 * SEGMENT_OCTETS + 120, transaction)
    parts = segments(content)
    missing = parts[2]

    sband.send(metadata(transaction, name, len(content)))
    for offset, data in parts:
        if (offset, data) != missing:
            sband.send(file_data(transaction, offset, data))
    sband.send(end_of_file(transaction, modular_checksum(content), len(content)))
    nak = from_ground(uplink, NAK_DIRECTIVE)
    asked = nak_segments(nak.body)
    for offset, data in parts:
        if any(start <= offset < end for start, end in asked):
            sband.send(file_data(transaction, offset, data))
    finished = from_ground(uplink, FINISHED_DIRECTIVE)
    sband.send(finished_ack(transaction))

    assert nak.transaction == transaction
    assert asked == [(missing[0], missing[0] + SEGMENT_OCTETS)]
    assert finished.transaction == transaction
    assert state_once(transaction, "COMPLETED")["state"] == "COMPLETED"
    assert bucket_object(name) == content


def test_a_transfer_whose_pdus_stop_is_suspended_and_completes_once_resumed(
    uplink, sband, transaction
):
    name = f"IMG-TEST-{transaction}"
    content = file_of(4 * SEGMENT_OCTETS, transaction)
    first, *rest = segments(content)

    sband.send(metadata(transaction, name, len(content)))
    sband.send(file_data(transaction, *first))
    paused = state_once(transaction, "PAUSED", wait_s=60)
    httpx2.post(f"{TRANSFERS_URL}/{paused['id']}:resume", timeout=10).raise_for_status()
    for offset, data in rest:
        sband.send(file_data(transaction, offset, data))
    sband.send(end_of_file(transaction, modular_checksum(content), len(content)))
    from_ground(uplink, FINISHED_DIRECTIVE, wait_s=30)
    sband.send(finished_ack(transaction))

    assert paused["state"] == "PAUSED"
    assert state_once(transaction, "COMPLETED")["state"] == "COMPLETED"
    assert bucket_object(name) == content


def link_frames_in(link: str = "SBAND_FRAME_IN.vc2") -> int:
    """What a link has taken in: Frames for the Frame link, packets for its S-band channel."""
    response = httpx2.get(f"{YAMCS_URL}/api/links/{YAMCS_INSTANCE}/{link}", timeout=10)
    response.raise_for_status()
    return int(response.json().get("dataInCount", 0))


def test_idle_s_band_frames_are_taken_and_carry_no_packet_on(sband):
    frames_before = link_frames_in("SBAND_FRAME_IN")
    packets_before = link_frames_in()

    for _ in range(50):
        sband.send_idle()
    time.sleep(2)

    assert link_frames_in("SBAND_FRAME_IN") - frames_before == 50
    assert link_frames_in() == packets_before


def test_the_s_band_link_takes_225_frames_a_second_paced_as_the_simulator_sends_them(
    sband, transaction
):
    before = link_frames_in()
    seconds, rate = 30, 225
    start = time.monotonic()
    sent = 0
    # Packets on another APID, which the CFDP service never sees, as full as a File Data PDU's.
    filler = file_data(transaction, 0, bytes(SEGMENT_OCTETS))
    for second in range(seconds):
        # Each second's Frames go in 8 slices across it, as the Simulator sends them.
        for slice_index in range(8):
            for _ in range(-(-rate // 8)):
                if sent < (second + 1) * rate:
                    sband.send(filler, apid=CFDP_APID - 1)
                    sent += 1
            time.sleep(max(0.0, start + second + (slice_index + 1) / 8 - time.monotonic()))
    time.sleep(3)

    assert link_frames_in() - before == sent


def test_the_onboard_softwares_own_file_downlink_lands_whole_with_a_lost_segment_naked(
    uplink, sband
):
    # A small Image, so the test is quick; its bytes come from its number like any Image's.
    number = int(time.time()) % 900_000 + 100_000
    size = 4 * SEGMENT_OCTETS + 300
    image = ImageRecord(
        number=number,
        taken_at=datetime(2026, 11, 1, 14, tzinfo=UTC),
        bands=Bands.PAN,
        size_bytes=size,
        sight=None,
        body_rate_deg_s=0.0,
        pointing_error_deg=0.0,
        adcs_mode=AdcsMode.NADIR,
    )
    software = onboard_software(
        SoftwareState(
            payload_store=(image,),
            next_image_number=number + 1,
            next_transaction=int(time.time() * 10) % (1 << 31),
        )
    )
    now = datetime.now(UTC)
    software.receive(SBAND_TX_ON, now)
    software.receive(fs_downlink(number), now)
    software.tick(now, Charged())
    software.take_reports(10_000)

    pdus = software.take_sband_pdus(20, now)
    lost = pdus[3]
    for pdu in pdus:
        if pdu is not lost:
            sband.send(pdu)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            frame, _ = uplink.recvfrom(4096)
        except TimeoutError:
            continue
        software.receive(frame, datetime.now(UTC))
        replies = software.take_sband_pdus(20, datetime.now(UTC))
        for pdu in replies:
            sband.send(pdu)
        if replies and replies[-1][12] == ACK_DIRECTIVE:
            break

    name = file_name(number, Bands.PAN)
    assert bucket_once(name) == image_bytes(number, 0, size)


def fs_downlink(number: int) -> bytes:
    """FS_DOWNLINK of Image `number`: the recorded Command with its number changed."""
    packet = bytearray(FS_DOWNLINK_1[5:-2])
    # After the primary header (6), the PUS-C header (5) and the function ID (2).
    packet[13:17] = number.to_bytes(4)
    return with_packet(FS_DOWNLINK_1, bytes(packet))


def bucket_once(name: str, *, wait_s: float = 15) -> bytes:
    deadline = time.monotonic() + wait_s
    while True:
        response = httpx2.get(
            f"{YAMCS_URL}/api/storage/buckets/{BUCKET}/objects/{name}", timeout=10
        )
        if response.status_code == 200 or time.monotonic() > deadline:
            response.raise_for_status()
            return response.content
        time.sleep(0.5)


def test_a_downlink_paused_between_passes_resumes_without_sending_again_what_came_down(
    uplink, sband
):
    number = int(time.time()) % 900_000 + 100_000
    size = 6 * SEGMENT_OCTETS
    image = ImageRecord(
        number=number,
        taken_at=datetime(2026, 11, 1, 14, tzinfo=UTC),
        bands=Bands.PAN,
        size_bytes=size,
        sight=None,
        body_rate_deg_s=0.0,
        pointing_error_deg=0.0,
        adcs_mode=AdcsMode.NADIR,
    )
    software = onboard_software(
        SoftwareState(
            payload_store=(image,),
            next_image_number=number + 1,
            next_transaction=int(time.time() * 10) % (1 << 31),
        )
    )
    now = datetime.now(UTC)
    software.receive(SBAND_TX_ON, now)
    software.receive(fs_downlink(number), now)
    software.tick(now, Charged())
    software.take_reports(10_000)
    # The first Pass ends after the Metadata and three segments; the rest go out into the void.
    first_pass = software.take_sband_pdus(4, now)
    for pdu in first_pass:
        sband.send(pdu)
    unheard = software.take_sband_pdus(20, now)
    transaction = software.state.next_transaction - 1
    paused = state_once(transaction, "PAUSED", wait_s=60)

    # The next S-band Pass: the ground resumes. The EOF lost with the rest goes again after
    # 10 s, the ground NAKs what it lacks, and only those segments go again.
    httpx2.post(f"{TRANSFERS_URL}/{paused['id']}:resume", timeout=10).raise_for_status()
    uplink.settimeout(1)
    resent: list[int] = []
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        with contextlib.suppress(TimeoutError):
            frame, _ = uplink.recvfrom(4096)
            software.receive(frame, datetime.now(UTC))
        for pdu in software.take_sband_pdus(20, datetime.now(UTC)):
            if pdu[0] & 0x10:
                resent.append(struct.unpack(">I", pdu[12:16])[0])
            sband.send(pdu)
        if state_once(transaction, "COMPLETED", wait_s=0)["state"] == "COMPLETED":
            break

    assert len(unheard) == 4
    assert sorted(set(resent)) == [3000, 4000, 5000]
    assert bucket_once(file_name(number, Bands.PAN)) == image_bytes(number, 0, size)


@pytest.mark.parametrize(
    "bucket", ["payload", "payload-scenario", "payload-test", "payload-scenario-test"]
)
def test_each_payload_bucket_has_room_for_an_all_image(bucket):
    # A bucket holds 100 MB unless told otherwise, and an ALL Image is 200 MB.
    response = httpx2.get(f"{YAMCS_URL}/api/storage/buckets/{bucket}", timeout=10)
    response.raise_for_status()

    assert int(response.json()["maxSize"]) >= 2 * 200_000_000
