"""PING built by hand, octet by octet.

Yamcs is the real encoder; this is an independent build, so the tests can hold one to the other.
"""

import struct

from thrax.sim.ccsds import crc16_ccitt


def ping_frame_by_hand(sequence_count: int) -> bytes:
    """Return the TC Frame carrying PING with `sequence_count`, every octet built by hand."""
    # Version 000, Command, secondary header, APID 100; not split; 7 octets after the header.
    primary = struct.pack(">HHH", 0b000_1_1 << 11 | 100, 0b11 << 14 | sequence_count, 6)
    # PUS version 2 with all four acknowledgement flags; service 17, subtype 1; source 0.
    secondary = struct.pack(">BBBH", 0x2F, 17, 1, 0)
    packet = primary + secondary
    packet += struct.pack(">H", crc16_ccitt(packet))
    frame_length = 5 + len(packet) + 2
    # Version 00, bypass, data, spare; spacecraft 0x0B2; virtual channel 0; sequence number 0.
    header = struct.pack(">HHB", 0b00_1_0_00 << 10 | 0x0B2, 0 << 10 | frame_length - 1, 0)
    frame = header + packet
    return frame + struct.pack(">H", crc16_ccitt(frame))
