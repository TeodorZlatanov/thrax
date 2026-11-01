"""CFDP (CCSDS 727.0-B-5) as BALKAN-2-SIM sends a file: the PDUs of an acknowledged transfer.

The Onboard Software is the sender, entity 2, and Yamcs's CFDP service on the ground the receiver,
entity 1. Every PDU here is Class 2 (acknowledged), toward the receiver unless it says otherwise,
with no CRC and file sizes in 4 octets.
"""

import struct
from dataclasses import dataclass

ENTITY_ID_LENGTH = 2
SEQUENCE_NUMBER_LENGTH = 4
GROUND_ENTITY = 1
SPACECRAFT_ENTITY = 2

EOF_DIRECTIVE = 0x04
FINISHED_DIRECTIVE = 0x05
ACK_DIRECTIVE = 0x06
METADATA_DIRECTIVE = 0x07
NAK_DIRECTIVE = 0x08

SEGMENT_OCTETS = 1000
"""A File Data PDU's data: 1000 octets keep each PDU in one S-band Frame, and 4-octet aligned."""

_HEADER_LENGTH = 4 + ENTITY_ID_LENGTH + SEQUENCE_NUMBER_LENGTH + ENTITY_ID_LENGTH
_ACTIVE = 0b01
"""A transaction status: still going, as the ACK of Finished reports it."""


def _header(transaction: int, data_length: int, *, file_data: bool) -> bytes:
    # Version 001; directive or file data; toward the receiver; acknowledged; no CRC; small file.
    first = (0b001 << 5) | (int(file_data) << 4)
    # Not segmented; entity IDs and the sequence number each one less than their length.
    lengths = ((ENTITY_ID_LENGTH - 1) << 4) | (SEQUENCE_NUMBER_LENGTH - 1)
    return struct.pack(
        ">BHBHIH", first, data_length, lengths, SPACECRAFT_ENTITY, transaction, GROUND_ENTITY
    )


def _directive(transaction: int, body: bytes) -> bytes:
    return _header(transaction, len(body), file_data=False) + body


def _lv(text: str) -> bytes:
    encoded = text.encode("ascii")
    return bytes([len(encoded)]) + encoded


def metadata(transaction: int, file_name: str, size: int) -> bytes:
    """The Metadata PDU: the file's size and name, its checksum modular (type 0)."""
    return _directive(
        transaction,
        bytes([METADATA_DIRECTIVE, 0]) + struct.pack(">I", size) + _lv(file_name) * 2,
    )


def file_data(transaction: int, offset: int, data: bytes) -> bytes:
    """A File Data PDU: `data` from octet `offset` of the file."""
    body = struct.pack(">I", offset) + data
    return _header(transaction, len(body), file_data=True) + body


def end_of_file(transaction: int, checksum: int, size: int) -> bytes:
    """The EOF PDU: no error, the file's modular checksum and its size."""
    return _directive(transaction, bytes([EOF_DIRECTIVE, 0]) + struct.pack(">II", checksum, size))


def finished_ack(transaction: int) -> bytes:
    """The ACK of the receiver's Finished PDU, which ends the transfer."""
    return _directive(
        transaction, bytes([ACK_DIRECTIVE, (FINISHED_DIRECTIVE << 4) | 0b0001, _ACTIVE])
    )


def modular_checksum(data: bytes, offset: int = 0) -> int:
    """CFDP's modular checksum of `data` placed at `offset` in a file: its aligned 4-octet sum."""
    total = 0
    for index, octet in enumerate(data):
        total += octet << (8 * (3 - (offset + index) % 4))
    return total % (1 << 32)


@dataclass(frozen=True)
class Received:
    """A directive PDU from the ground: which transaction, which directive, and what follows."""

    transaction: int
    directive: int
    body: bytes
    """Everything after the directive code."""


class NotADirective(Exception):
    """A PDU the sender can't read, or one not meant for it."""


def received(pdu: bytes) -> Received:
    """Read a directive PDU from the ground; raises NotADirective for anything else."""
    if len(pdu) < _HEADER_LENGTH + 1:
        raise NotADirective(f"{len(pdu)} octets is too short for a directive")
    first, data_length, lengths = struct.unpack(">BHB", pdu[:4])
    if first >> 5 != 0b001 or first & 0b1_0000:
        raise NotADirective("not a version 1 directive PDU")
    if lengths != ((ENTITY_ID_LENGTH - 1) << 4) | (SEQUENCE_NUMBER_LENGTH - 1):
        raise NotADirective("entity IDs or sequence numbers of another length")
    _, transaction, _ = struct.unpack(">HIH", pdu[4:_HEADER_LENGTH])
    data = pdu[_HEADER_LENGTH : _HEADER_LENGTH + data_length]
    return Received(transaction=transaction, directive=data[0], body=data[1:])


def nak_segments(body: bytes) -> list[tuple[int, int]]:
    """The segments a NAK asks for again, as (start, end) octet offsets, end exclusive."""
    # The scope comes first; the segment requests follow it in pairs.
    pairs = body[8:]
    return [
        struct.unpack(">II", pairs[at : at + 8]) for at in range(0, len(pairs) - len(pairs) % 8, 8)
    ]
