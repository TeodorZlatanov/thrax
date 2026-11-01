"""CFDP (CCSDS 727.0-B-5) as BALKAN-2-SIM sends a file: the PDUs of an acknowledged transfer.

The Onboard Software is the sender, entity 2, and Yamcs's CFDP service on the ground the receiver,
entity 1. Every PDU here is Class 2 (acknowledged), toward the receiver unless it says otherwise,
with no CRC and file sizes in 4 octets.
"""

import struct
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta

ENTITY_ID_LENGTH = 2
SEQUENCE_NUMBER_LENGTH = 4
GROUND_ENTITY = 1
SPACECRAFT_ENTITY = 2

EOF_DIRECTIVE = 0x04
FINISHED_DIRECTIVE = 0x05
ACK_DIRECTIVE = 0x06
METADATA_DIRECTIVE = 0x07
NAK_DIRECTIVE = 0x08

EOF_AGAIN_AFTER = timedelta(seconds=10)
"""How long the sender waits for the EOF's ACK before sending it again."""
EOF_TRIES = 5
"""EOF goes at most this many times; Yamcs NAKs or finishes once one arrives."""
GIVE_UP_AFTER = timedelta(days=2)
"""A transfer whose Finished never comes is cancelled after this long."""
CANCEL_CONDITION = 0b1111
"""CFDP's condition code for a cancel request, which ends the receiver's transfer too."""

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


def end_of_file(transaction: int, checksum: int, size: int, *, condition: int = 0) -> bytes:
    """The EOF PDU: no error unless `condition` says so, the file's checksum and its size."""
    return _directive(
        transaction,
        bytes([EOF_DIRECTIVE, condition << 4]) + struct.pack(">II", checksum, size),
    )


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


def _content_word(number: int) -> bytes:
    """The 4 octets Image `number`'s file repeats: its bytes are a pattern, not pixels."""
    return struct.pack(">I", (number * 0x9E3779B1 + 0x5BD1E995) % (1 << 32))


def image_bytes(number: int, offset: int, length: int) -> bytes:
    """Octets `offset` to `offset + length` of Image `number`'s file, made from its number.

    The same Image always gives the same bytes, so its checksum and its NAKed segments are real.
    """
    word = _content_word(number)
    start = offset % 4
    repeated = word * ((start + length) // 4 + 1)
    return repeated[start : start + length]


def image_checksum(number: int, size: int) -> int:
    """The modular checksum of Image `number`'s `size`-octet file, without reading it all.

    Every aligned word is the same, so the sum is the word times their count, plus the last
    partial word.
    """
    whole, rest = divmod(size, 4)
    word = int.from_bytes(_content_word(number))
    return (word * whole + modular_checksum(_content_word(number)[:rest], whole * 4)) % (1 << 32)


class Transfer:
    """One File Downlink under way: what goes down next, and the ground's replies.

    The first PDUs out are Metadata, then the File Data in order, then EOF, sent again every 10 s
    until its ACK comes, 5 times at most. A NAK puts the segments it asks for at the front, each
    once however often it is asked for before it goes: between Passes the ground asks again every
    2 s while nothing can go down. Finished is answered with its ACK, which ends it. One whose
    Finished never comes is cancelled after 2 days.
    """

    def __init__(
        self, transaction: int, number: int, file_name: str, size: int, started_at: datetime
    ) -> None:
        """Send Image `number`, `size` octets, as `file_name` in transaction `transaction`."""
        self.transaction = transaction
        self.number = number
        self.file_name = file_name
        self.size = size
        self._started_at = started_at
        self._metadata_sent = False
        self._next_offset = 0
        self._eof_sent_at: datetime | None = None
        self._eof_tries = 0
        self._eof_acknowledged = False
        self._again: deque[bytes] = deque()
        """Directives to send before anything else: Metadata again, an ACK, the cancelling EOF."""
        self._wanted: dict[int, int] = {}
        """The segments a NAK asked for, start to end, in the order asked; each one once."""
        self._finished_heard = False
        self.cancelled = False

    def take(self, most: int, now: datetime) -> list[bytes]:
        """Remove and return the next `most` PDUs at most at `now`, in the order they go down."""
        if not self.cancelled and now - self._started_at >= GIVE_UP_AFTER:
            self.cancelled = True
            self._again = deque(
                [
                    end_of_file(
                        self.transaction,
                        image_checksum(self.number, self.size),
                        self.size,
                        condition=CANCEL_CONDITION,
                    )
                ]
            )
        taken: list[bytes] = []
        while len(taken) < most:
            pdu = self._next(now)
            if pdu is None:
                break
            taken.append(pdu)
        return taken

    def _next(self, now: datetime) -> bytes | None:
        if self._again:
            return self._again.popleft()
        if self.cancelled:
            return None
        if self._wanted:
            start = next(iter(self._wanted))
            return self._segment(start, self._wanted.pop(start))
        if not self._metadata_sent:
            self._metadata_sent = True
            return metadata(self.transaction, self.file_name, self.size)
        if self._next_offset < self.size:
            offset = self._next_offset
            self._next_offset = min(self.size, offset + SEGMENT_OCTETS)
            return self._segment(offset, self._next_offset)
        due = self._eof_sent_at is None or now - self._eof_sent_at >= EOF_AGAIN_AFTER
        if not self._eof_acknowledged and self._eof_tries < EOF_TRIES and due:
            self._eof_sent_at = now
            self._eof_tries += 1
            return end_of_file(self.transaction, image_checksum(self.number, self.size), self.size)
        return None

    def _segment(self, start: int, end: int) -> bytes:
        return file_data(self.transaction, start, image_bytes(self.number, start, end - start))

    def hear(self, pdu: Received) -> None:
        """Take a PDU from the ground about this transfer: a NAK, the EOF's ACK, or Finished."""
        if pdu.directive == NAK_DIRECTIVE:
            for start, end in nak_segments(pdu.body):
                if start == 0 and end == 0:
                    # A NAK for the Metadata: it didn't arrive.
                    again = metadata(self.transaction, self.file_name, self.size)
                    if again not in self._again:
                        self._again.append(again)
                    continue
                for offset in range(start, min(end, self.size), SEGMENT_OCTETS):
                    self._wanted.setdefault(offset, min(offset + SEGMENT_OCTETS, end, self.size))
        elif pdu.directive == ACK_DIRECTIVE and pdu.body[:1] and pdu.body[0] >> 4 == EOF_DIRECTIVE:
            self._eof_acknowledged = True
        elif pdu.directive == FINISHED_DIRECTIVE and not self._finished_heard:
            self._finished_heard = True
            self._again.append(finished_ack(self.transaction))

    @property
    def done(self) -> bool:
        """Finished came and its ACK has gone down, or the cancelling EOF has."""
        return (self._finished_heard or self.cancelled) and not self._again
