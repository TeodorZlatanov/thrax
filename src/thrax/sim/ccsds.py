"""CCSDS TM transfer Frames and Space Packets, built by hand as BALKAN-2-SIM's radio sends them.

Frame: CCSDS 132.0-B-3 (TM Space Data Link Protocol). Space Packet: CCSDS 133.0-B-2. PUS-C TM
secondary header: ECSS-E-ST-70-41C. The layouts are derived field by field in
`docs/notes/frame-decoding.md`.
"""

import binascii
import struct
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

FRAME_LENGTH = 256
SPACECRAFT_ID = 0x0B2
"""Thrax assumption: BALKAN-2's real CCSDS spacecraft ID isn't published."""

LIVE_CHANNEL = 0
"""The virtual channel for live Telemetry and reports."""
DUMP_CHANNEL = 1
"""The virtual channel for packets dumped from the Onboard store, which Yamcs keeps from the live
values."""

SBAND_CHANNEL = 2
"""S-band's own virtual channel, which carries the CFDP PDUs of a File Downlink."""
SBAND_FRAME_LENGTH = 1115
"""The S-band transmitter's Frames: a common CCSDS length, about 224 a second at 2 Mbit/s."""
CFDP_APID = 2045
"""The APID of the packets that carry CFDP PDUs, down over S-band and up over UHF."""
IDLE_APID = 0x7FF
IDLE_FILL = 0x55

GPS_EPOCH = datetime(1980, 1, 6, tzinfo=UTC)
GPS_MINUS_UTC_S = 18
"""Leap seconds between GPS time and UTC, unchanged since 2017-01-01."""
GPS_MINUS_UTC_SINCE = datetime(2017, 1, 1, tzinfo=UTC)

CUC_FRACTION_STEPS = 1 << 16

_FRAME_HEADER_LENGTH = 6
_FRAME_ERROR_CONTROL_LENGTH = 2
_PACKET_HEADER_LENGTH = 6

FRAME_DATA_FIELD_LENGTH = FRAME_LENGTH - _FRAME_HEADER_LENGTH - _FRAME_ERROR_CONTROL_LENGTH
SMALLEST_IDLE_PACKET = _PACKET_HEADER_LENGTH + 1
"""A Frame's packets must leave at least this much room: the idle packet that fills the rest."""
_SEQUENCE_COUNT_MODULUS = 1 << 14


def crc16_ccitt(data: bytes) -> int:
    """Return the CRC-16-CCITT of `data` (polynomial 0x1021, initial value 0xFFFF).

    Both the Frame error control field and the PUS packet error control use it. `crc_hqx` is the
    same CRC, shifted a bit at a time as `docs/notes/command-packet.md` works it, done in C: S-band
    sends 224 Frames of 1115 octets a second, too many for a loop in Python.
    """
    return binascii.crc_hqx(data, 0xFFFF)


def gps_seconds(utc: datetime) -> int:
    """Return the whole GPS seconds at `utc`.

    GPS time counts every second since its epoch, so it runs `GPS_MINUS_UTC_S` ahead of UTC.
    Raises ValueError before 2017, when fewer leap seconds separated them.
    """
    if utc < GPS_MINUS_UTC_SINCE:
        raise ValueError(f"{utc} is before {GPS_MINUS_UTC_SINCE}; the leap seconds differ")
    since_epoch = utc - GPS_EPOCH
    return since_epoch.days * 86_400 + since_epoch.seconds + GPS_MINUS_UTC_S


def from_gps_seconds(seconds: int) -> datetime:
    """Return the UTC time `seconds` whole GPS seconds after the GPS epoch; since 2017 only."""
    return GPS_EPOCH + timedelta(seconds=seconds - GPS_MINUS_UTC_S)


def cuc_time(utc: datetime) -> bytes:
    """Return `utc` as a 6-octet CUC time: 4 octets of GPS seconds and 2 of 1/65536 s.

    The fraction is rounded to the nearest step, so a time `from_cuc_time` read, which Python
    holds to the microsecond, encodes back to the same octets.
    """
    seconds = gps_seconds(utc)
    fraction = round((utc - GPS_EPOCH).microseconds * CUC_FRACTION_STEPS / 1_000_000)
    if fraction == CUC_FRACTION_STEPS:
        seconds, fraction = seconds + 1, 0
    return struct.pack(">IH", seconds, fraction)


def from_cuc_time(octets: bytes) -> datetime:
    """Return the time a 6-octet CUC time names: `cuc_time`'s inverse, to 1/65536 s."""
    seconds, fraction = struct.unpack(">IH", octets)
    return GPS_EPOCH + timedelta(
        seconds=seconds - GPS_MINUS_UTC_S, microseconds=fraction * 1_000_000 / CUC_FRACTION_STEPS
    )


def space_packet(
    apid: int, sequence_count: int, data_field: bytes, *, secondary_header: bool
) -> bytes:
    """Return a TM Space Packet: the 6-octet primary header, then the data field as given.

    The packet is unsegmented, and its data length field is the data field's length minus one.
    """
    first_word = (0 << 13) | (0 << 12) | (int(secondary_header) << 11) | apid
    second_word = (0b11 << 14) | (sequence_count % _SEQUENCE_COUNT_MODULUS)
    return struct.pack(">HHH", first_word, second_word, len(data_field) - 1) + data_field


def pus_tm_packet(
    apid: int,
    sequence_count: int,
    *,
    service: int,
    subtype: int,
    message_counter: int,
    utc: datetime,
    source_data: bytes,
) -> bytes:
    """Return a PUS-C TM packet: the PUS-C secondary header, the source data, and its CRC."""
    secondary_header = struct.pack(
        ">BBBHH", 0x20, service, subtype, message_counter % 0x10000, 0
    ) + cuc_time(utc)
    # Two placeholder octets make the data length field count the CRC, which covers the rest.
    without_crc = space_packet(
        apid,
        sequence_count,
        secondary_header + source_data + b"\0\0",
        secondary_header=True,
    )[:-2]
    return without_crc + struct.pack(">H", crc16_ccitt(without_crc))


def idle_packet(length: int) -> bytes:
    """Return an idle Space Packet of exactly `length` octets, which Yamcs discards."""
    return space_packet(
        IDLE_APID,
        0,
        bytes([IDLE_FILL]) * (length - _PACKET_HEADER_LENGTH),
        secondary_header=False,
    )


def tm_frame(
    packets: Sequence[bytes],
    *,
    master_count: int,
    virtual_count: int,
    virtual_channel: int = LIVE_CHANNEL,
    frame_length: int = FRAME_LENGTH,
) -> bytes:
    """Return one TM transfer Frame on `virtual_channel` carrying `packets` in order.

    The rest of the data field is one idle packet, and the last two octets are the CRC. No packet
    spans two Frames, so the first packet always starts at the data field's first octet. UHF's
    Frames are `FRAME_LENGTH` long, S-band's `SBAND_FRAME_LENGTH`.
    """
    carried = b"".join(packets)
    fill = frame_length - _FRAME_HEADER_LENGTH - _FRAME_ERROR_CONTROL_LENGTH - len(carried)
    if fill < SMALLEST_IDLE_PACKET:
        raise ValueError(f"{len(carried)} octets of packets leave no room for the idle packet")
    # Version 0, spacecraft ID, the virtual channel, no operational control field.
    identification = (0 << 14) | (SPACECRAFT_ID << 4) | (virtual_channel << 1) | 0
    # No secondary header, packets in order, segment length ID 11, a packet starts at octet 0.
    data_field_status = (0b11 << 11) | 0
    header = struct.pack(
        ">HBBH", identification, master_count % 256, virtual_count % 256, data_field_status
    )
    without_crc = header + carried + idle_packet(fill)
    return without_crc + struct.pack(">H", crc16_ccitt(without_crc))
