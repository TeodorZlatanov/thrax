"""Decoding the TC Frames and Command packets that reach BALKAN-2-SIM, by hand like the encoder.

Frame: CCSDS 232.0-B-4 (TC Space Data Link Protocol), bypass (Type-BD) Frames with a CRC-16 error
control field and no segment header. Packet: CCSDS 133.0-B-2 with a PUS-C TC secondary header
(ECSS-E-ST-70-41C) and a CRC-16-CCITT.
"""

import struct
from dataclasses import dataclass

from thrax.sim.ccsds import CFDP_APID, SPACECRAFT_ID, crc16_ccitt
from thrax.sim.housekeeping import HOUSEKEEPING_APID

COMMAND_APID = HOUSEKEEPING_APID
"""One application carries Housekeeping down and Commands up."""

VIRTUAL_CHANNEL = 0
PUS_VERSION = 2

_FRAME_HEADER = struct.Struct(">HHB")
_PACKET_HEADER = struct.Struct(">HHH")
_SECONDARY_HEADER = struct.Struct(">BBBH")
_CRC_LENGTH = 2


class DroppedFrame(ValueError):
    """A Frame the Onboard Software throws away unread; the message says why."""


@dataclass(frozen=True)
class Telecommand:
    """One Command as it arrived, before the Onboard Software decides what to do with it."""

    request_id: bytes
    """The first four octets of the packet's primary header, which every report repeats."""
    sequence_count: int
    ack_flags: int
    service: int
    subtype: int
    source_id: int
    application_data: bytes


@dataclass(frozen=True)
class GroundPdu:
    """A CFDP PDU the ground's CFDP service sent up, for the File Downlink under way."""

    pdu: bytes


def decode_uplink_frame(
    frame: bytes, spacecraft_id: int = SPACECRAFT_ID
) -> Telecommand | GroundPdu:
    """Return what a TC Frame to `spacecraft_id` carries: a Command, or a CFDP PDU on its own APID.

    Raises DroppedFrame when anything in the Frame or its packet is wrong.
    """
    packet = _frame_data(frame, spacecraft_id)
    if len(packet) >= 2 and int.from_bytes(packet[:2]) & 0x7FF == CFDP_APID:
        return _decode_cfdp_packet(packet)
    return decode_tc_packet(packet)


def _decode_cfdp_packet(packet: bytes) -> GroundPdu:
    """A CFDP packet: no secondary header, and a CRC that Yamcs's postprocessor added."""
    if len(packet) < _PACKET_HEADER.size + _CRC_LENGTH:
        raise DroppedFrame(f"a {len(packet)}-octet packet is shorter than its header")
    _, _, data_length = _PACKET_HEADER.unpack_from(packet)
    if data_length + 1 + _PACKET_HEADER.size != len(packet):
        raise DroppedFrame("the CFDP packet's length field doesn't match the Frame")
    if crc16_ccitt(packet[:-_CRC_LENGTH]) != int.from_bytes(packet[-_CRC_LENGTH:]):
        raise DroppedFrame("the CFDP packet's CRC is wrong")
    return GroundPdu(pdu=packet[_PACKET_HEADER.size : -_CRC_LENGTH])


def decode_tc_frame(frame: bytes) -> Telecommand:
    """Return the one Command a TC Frame carries.

    Raises DroppedFrame when anything in the Frame or its packet is wrong, so a corrupted or
    misdirected Command can never run.
    """
    return decode_tc_packet(_frame_data(frame, SPACECRAFT_ID))


def _frame_data(frame: bytes, expected_id: int) -> bytes:
    """Check a TC Frame and return its data field; raises DroppedFrame."""
    if len(frame) < _FRAME_HEADER.size + _CRC_LENGTH:
        raise DroppedFrame(f"a {len(frame)}-octet Frame is shorter than its header")
    identification, channel_and_length, _sequence_number = _FRAME_HEADER.unpack_from(frame)
    version = identification >> 14
    bypass = identification >> 13 & 1
    control_command = identification >> 12 & 1
    spacecraft_id = identification & 0x3FF
    virtual_channel = channel_and_length >> 10
    frame_length = (channel_and_length & 0x3FF) + 1
    if version != 0:
        raise DroppedFrame(f"Frame version {version}")
    if spacecraft_id != expected_id:
        raise DroppedFrame(f"spacecraft ID {spacecraft_id:#05x}")
    if virtual_channel != VIRTUAL_CHANNEL:
        raise DroppedFrame(f"virtual channel {virtual_channel}")
    if not bypass or control_command:
        raise DroppedFrame("not a bypass data Frame")
    if frame_length != len(frame):
        raise DroppedFrame(f"the length field says {frame_length} octets, {len(frame)} arrived")
    if crc16_ccitt(frame[:-_CRC_LENGTH]) != int.from_bytes(frame[-_CRC_LENGTH:]):
        raise DroppedFrame("the Frame's CRC is wrong")
    return frame[_FRAME_HEADER.size : -_CRC_LENGTH]


def decode_tc_packet(packet: bytes) -> Telecommand:
    """Return the Command one TC packet carries, its CRC included; raises DroppedFrame."""
    if len(packet) < _PACKET_HEADER.size + _CRC_LENGTH:
        raise DroppedFrame(f"a {len(packet)}-octet packet is shorter than its header")
    identification, sequence, data_length = _PACKET_HEADER.unpack_from(packet)
    version = identification >> 13
    packet_type = identification >> 12 & 1
    secondary_header = identification >> 11 & 1
    apid = identification & 0x7FF
    if version != 0:
        raise DroppedFrame(f"packet version {version}")
    if packet_type != 1:
        raise DroppedFrame("a TM packet in a TC Frame")
    if apid != COMMAND_APID:
        raise DroppedFrame(f"APID {apid}")
    # A Frame carries exactly one packet, and an insert exactly one Command, so it fills the rest.
    if data_length + 1 + _PACKET_HEADER.size != len(packet):
        raise DroppedFrame(
            f"the packet's length field says {data_length + 7} octets, "
            f"the Frame holds {len(packet)}"
        )
    if crc16_ccitt(packet[:-_CRC_LENGTH]) != int.from_bytes(packet[-_CRC_LENGTH:]):
        raise DroppedFrame("the packet's CRC is wrong")
    secondary_header_end = _PACKET_HEADER.size + _SECONDARY_HEADER.size
    if not secondary_header or len(packet) < secondary_header_end + _CRC_LENGTH:
        raise DroppedFrame("no PUS-C secondary header")
    version_and_flags, service, subtype, source_id = _SECONDARY_HEADER.unpack_from(
        packet, _PACKET_HEADER.size
    )
    if version_and_flags >> 4 != PUS_VERSION:
        raise DroppedFrame(f"PUS version {version_and_flags >> 4}")
    return Telecommand(
        request_id=packet[:4],
        sequence_count=sequence & 0x3FFF,
        ack_flags=version_and_flags & 0xF,
        service=service,
        subtype=subtype,
        source_id=source_id,
        application_data=packet[secondary_header_end:-_CRC_LENGTH],
    )
