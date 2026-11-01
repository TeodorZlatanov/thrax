"""The CFDP sender's PDUs, octet by octet against CCSDS 727.0-B-5, and its replies."""

import struct
from datetime import UTC, datetime, timedelta

from thrax.sim.onboard.cfdp import (
    ACK_DIRECTIVE,
    FINISHED_DIRECTIVE,
    NAK_DIRECTIVE,
    SEGMENT_OCTETS,
    Received,
    Transfer,
    end_of_file,
    file_data,
    image_bytes,
    image_checksum,
    metadata,
    modular_checksum,
    received,
)

TRANSACTION = 0x01020304
STARTED = datetime(2026, 11, 1, 14, tzinfo=UTC)
# Version 001, toward the receiver, acknowledged, no CRC: 0x20 for a directive, 0x30 for data.
# Then the data length, entity IDs of 2 octets and a sequence number of 4 (0x13), source 2,
# the transaction and destination 1.
IDS = bytes.fromhex("13 0002 01020304 0001")


def test_metadata_carries_its_size_and_the_file_name_twice():
    pdu = metadata(TRANSACTION, "IMG-000001-PAN", 25_000_000)

    name = bytes([14]) + b"IMG-000001-PAN"
    body = bytes([0x07, 0x00]) + struct.pack(">I", 25_000_000) + name + name
    assert pdu == bytes([0x20]) + struct.pack(">H", len(body)) + IDS + body


def test_file_data_carries_its_offset_then_its_data():
    pdu = file_data(TRANSACTION, 3000, b"abcd")

    assert pdu == bytes([0x30, 0x00, 0x08]) + IDS + struct.pack(">I", 3000) + b"abcd"


def test_eof_carries_no_error_the_checksum_and_the_size():
    pdu = end_of_file(TRANSACTION, 0xDEADBEEF, 5000)

    assert pdu == bytes([0x20, 0x00, 0x0A]) + IDS + bytes.fromhex("04 00 deadbeef 00001388")


def test_the_modular_checksum_adds_aligned_words_wherever_the_data_falls():
    data = bytes(range(1, 11))

    whole = modular_checksum(data)
    split = (modular_checksum(data[:3]) + modular_checksum(data[3:], 3)) % (1 << 32)

    assert whole == (0x01020304 + 0x05060708 + 0x090A0000) % (1 << 32)
    assert split == whole


def test_an_images_bytes_are_the_same_every_time_and_its_checksum_matches_them():
    size = 2 * SEGMENT_OCTETS + 6
    content = image_bytes(7, 0, size)

    assert image_bytes(7, 1000, 6) == content[1000:1006]
    assert image_checksum(7, size) == modular_checksum(content)
    assert image_bytes(8, 0, 4) != content[:4]


def directive(transaction: int, code: int, body: bytes) -> Received:
    return Received(transaction=transaction, directive=code, body=body)


def test_a_transfer_sends_metadata_its_segments_in_order_then_eof():
    transfer = Transfer(TRANSACTION, 7, "IMG-000007-PAN", 2 * SEGMENT_OCTETS + 6, STARTED)

    pdus = transfer.take(10, STARTED)

    assert [received_kind(pdu) for pdu in pdus] == ["metadata", 0, 1000, 2000, "eof"]
    assert transfer.take(10, STARTED + timedelta(seconds=9)) == []


def received_kind(pdu: bytes) -> str | int:
    if pdu[0] & 0x10:
        return struct.unpack(">I", pdu[12:16])[0]
    return {0x07: "metadata", 0x04: "eof", 0x06: "ack"}[pdu[12]]


def test_a_nak_sends_the_segments_asked_for_again_and_finished_is_acknowledged():
    transfer = Transfer(TRANSACTION, 7, "IMG-000007-PAN", 3 * SEGMENT_OCTETS, STARTED)
    transfer.take(10, STARTED)

    # The scope, then one segment request: 1000 to 2000.
    transfer.hear(directive(TRANSACTION, NAK_DIRECTIVE, struct.pack(">IIII", 0, 3000, 1000, 2000)))
    again = transfer.take(10, STARTED + timedelta(seconds=1))
    transfer.hear(directive(TRANSACTION, FINISHED_DIRECTIVE, bytes([0x00])))
    ack = transfer.take(10, STARTED + timedelta(seconds=2))

    assert [received_kind(pdu) for pdu in again] == [1000]
    assert again[0][16:] == image_bytes(7, 1000, 1000)
    assert [received_kind(pdu) for pdu in ack] == ["ack"]
    assert received(ack[0]) == Received(
        TRANSACTION, ACK_DIRECTIVE, bytes([(FINISHED_DIRECTIVE << 4) | 1, 0b01])
    )
    assert transfer.done


def test_eof_goes_again_every_10_s_until_acknowledged_however_long_it_takes():
    transfer = Transfer(TRANSACTION, 7, "IMG-000007-PAN", SEGMENT_OCTETS, STARTED)
    transfer.take(10, STARTED)

    sent = [
        [received_kind(pdu) for pdu in transfer.take(10, STARTED + timedelta(seconds=s))]
        for s in (5, 10, 20, 30, 40, 50, 60, 3600)
    ]

    # Lost at a Pass's end, EOFs must keep coming at the next, or the ground waits for good.
    assert sent == [[], ["eof"], ["eof"], ["eof"], ["eof"], ["eof"], ["eof"], ["eof"]]


def test_an_acknowledged_eof_goes_no_more():
    transfer = Transfer(TRANSACTION, 7, "IMG-000007-PAN", SEGMENT_OCTETS, STARTED)
    transfer.take(10, STARTED)

    transfer.hear(directive(TRANSACTION, ACK_DIRECTIVE, bytes([0x40, 0x01])))

    assert transfer.take(10, STARTED + timedelta(seconds=10)) == []


def test_a_transfer_with_no_finished_in_2_days_ends_with_a_cancelling_eof():
    transfer = Transfer(TRANSACTION, 7, "IMG-000007-PAN", SEGMENT_OCTETS, STARTED)
    transfer.take(10, STARTED)

    [cancel] = transfer.take(10, STARTED + timedelta(days=2))

    assert received(cancel).directive == 0x04
    assert received(cancel).body[0] >> 4 == 0b1111
    assert transfer.done


def test_the_same_nak_heard_again_and_again_between_passes_sends_each_segment_once():
    transfer = Transfer(TRANSACTION, 7, "IMG-000007-PAN", 4 * SEGMENT_OCTETS, STARTED)
    transfer.take(10, STARTED)
    nak = directive(
        TRANSACTION, NAK_DIRECTIVE, struct.pack(">IIIIII", 0, 4000, 1000, 2000, 3000, 4000)
    )

    # With S-band off nothing is taken, and the ground NAKs every 2 s for a whole Pass.
    for _ in range(300):
        transfer.hear(nak)
    again = transfer.take(10_000, STARTED + timedelta(minutes=20))

    # Then the EOF, as its next try is long due.
    assert [received_kind(pdu) for pdu in again] == [1000, 3000, "eof"]


def test_a_segment_naked_again_after_it_went_goes_again():
    transfer = Transfer(TRANSACTION, 7, "IMG-000007-PAN", 3 * SEGMENT_OCTETS, STARTED)
    transfer.take(10, STARTED)
    nak = directive(TRANSACTION, NAK_DIRECTIVE, struct.pack(">IIII", 0, 3000, 1000, 2000))

    transfer.hear(nak)
    first = transfer.take(10, STARTED + timedelta(seconds=1))
    transfer.hear(nak)
    second = transfer.take(10, STARTED + timedelta(seconds=3))

    assert [received_kind(pdu) for pdu in first] == [1000]
    assert [received_kind(pdu) for pdu in second] == [1000]
