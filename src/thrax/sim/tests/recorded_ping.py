"""A PING TC Frame exactly as Yamcs 5.13.7 sent it, for tests that need a real Command's bytes.

Caught on 2026-10-29 from the thrax-test instance's TC link: the second Command after a restart, so
its sequence count is 1. No second TC encoder is written for the tests; they change copies of these
bytes instead.
"""

from thrax.sim.ccsds import crc16_ccitt

RECORDED_PING_FRAME = bytes.fromhex("20b20013001864c00100062f11010000d8a9c618")
RECORDED_PING_SEQUENCE_COUNT = 1

FRAME_HEADER_LENGTH = 5
CRC_LENGTH = 2


def with_frame_crc(frame: bytes) -> bytes:
    """Return `frame` with its last two octets replaced by the CRC of the rest."""
    return frame[:-CRC_LENGTH] + crc16_ccitt(frame[:-CRC_LENGTH]).to_bytes(2)


def with_packet(frame: bytes, packet: bytes) -> bytes:
    """Return `frame` carrying `packet` instead, with its length field and both CRCs made valid."""
    packet = packet[:-CRC_LENGTH] + crc16_ccitt(packet[:-CRC_LENGTH]).to_bytes(2)
    length = FRAME_HEADER_LENGTH + len(packet) + CRC_LENGTH
    header = bytearray(frame[:FRAME_HEADER_LENGTH])
    header[2:4] = ((header[2] & 0xFC) << 8 | (length - 1)).to_bytes(2)
    return with_frame_crc(bytes(header) + packet + b"\0\0")


def recorded_packet() -> bytes:
    """Return the packet inside the recorded Frame."""
    return RECORDED_PING_FRAME[FRAME_HEADER_LENGTH:-CRC_LENGTH]
