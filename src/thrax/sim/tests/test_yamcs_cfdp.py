"""File Downlink by CFDP through the real Yamcs: `./manage.py test-yamcs`.

The test stands in for BALKAN-2-SIM and the Ground Station Emulator on the thrax-test instance. It
sends CFDP PDUs in S-band Frames to the instance's S-band link, catches the PDUs Yamcs's CFDP
service sends back in its TC Frames, and reads the received file from the instance's bucket.
"""

import os
import socket
import struct
import time
from collections.abc import Iterator

import httpx2
import pytest

from thrax.sim.ccsds import (
    CFDP_APID,
    SBAND_CHANNEL,
    SBAND_FRAME_LENGTH,
    space_packet,
    tm_frame,
)
from thrax.sim.onboard.cfdp import (
    FINISHED_DIRECTIVE,
    NAK_DIRECTIVE,
    SEGMENT_OCTETS,
    Received,
    end_of_file,
    file_data,
    finished_ack,
    metadata,
    modular_checksum,
    nak_segments,
    received,
)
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


def link_frames_in() -> int:
    response = httpx2.get(f"{YAMCS_URL}/api/links/{YAMCS_INSTANCE}/SBAND_FRAME_IN.vc2", timeout=10)
    response.raise_for_status()
    return int(response.json().get("dataInCount", 0))


def test_the_s_band_link_takes_225_frames_a_second_without_loss(sband, transaction):
    before = link_frames_in()
    seconds, rate = 30, 225
    start = time.monotonic()
    sent = 0
    # Packets on another APID, which the CFDP service never sees, as full as a File Data PDU's.
    filler = file_data(transaction, 0, bytes(SEGMENT_OCTETS))
    for second in range(seconds):
        for _ in range(rate):
            sband.send(filler, apid=CFDP_APID - 1)
            sent += 1
        # Each second's Frames go in a burst, as the Simulator's tick sends them.
        time.sleep(max(0.0, start + second + 1 - time.monotonic()))
    time.sleep(3)

    assert link_frames_in() - before == sent
