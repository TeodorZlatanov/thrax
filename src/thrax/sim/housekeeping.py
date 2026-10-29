"""BALKAN-2-SIM's Housekeeping packet: PUS-C service 3, subtype 25, structure 1.

Each Telemetry parameter goes down as a raw integer. The XTCE database (`src/yamcs/`) holds the
same layout and the calibrations back to engineering units; the `yamcs` tests check the two agree.
"""

import struct
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum

from thrax.sim.ccsds import pus_tm_packet

HOUSEKEEPING_APID = 100
"""Thrax assumption: BALKAN-2's real APIDs aren't published."""

HOUSEKEEPING_SERVICE = 3
HOUSEKEEPING_REPORT = 25
STRUCTURE_ID = 1


class OnboardMode(IntEnum):
    """The onboard computer's mode; only NOMINAL exists until safe mode arrives."""

    NOMINAL = 1


class TransmitterState(IntEnum):
    """Whether the UHF transmitter is on."""

    OFF = 0
    ON = 1


@dataclass(frozen=True)
class Housekeeping:
    """One Housekeeping sample in engineering units, as the Operator reads it."""

    state_of_charge_pct: float
    battery_voltage_v: float
    battery_current_a: float
    """Positive while charging."""
    solar_input_w: float
    solar_array_current_a: float
    bus_load_w: float
    mode: OnboardMode
    uptime_s: int
    """Seconds since the Live Mission began."""
    transmitter: TransmitterState
    transmit_power_dbm: float
    packets_sent: int


# Big-endian: structure ID, then the parameters in the order of the table in the spec.
_SOURCE_DATA = struct.Struct(">BHHhHHHBIBhI")


def _raw(value: float, resolution: float) -> int:
    return round(value / resolution)


def source_data(sample: Housekeeping) -> bytes:
    """Return the packet's source data: the structure ID and every parameter as a raw integer."""
    return _SOURCE_DATA.pack(
        STRUCTURE_ID,
        _raw(sample.state_of_charge_pct, 0.01),
        _raw(sample.battery_voltage_v, 0.001),
        _raw(sample.battery_current_a, 0.001),
        _raw(sample.solar_input_w, 0.01),
        _raw(sample.solar_array_current_a, 0.001),
        _raw(sample.bus_load_w, 0.01),
        sample.mode,
        sample.uptime_s,
        sample.transmitter,
        _raw(sample.transmit_power_dbm, 0.1),
        sample.packets_sent % (1 << 32),
    )


def housekeeping_packet(sample: Housekeeping, *, sequence_count: int, utc: datetime) -> bytes:
    """Return the Housekeeping packet for `sample`, timed `utc`.

    The sequence count also serves as the PUS message type counter: Housekeeping is this APID's
    only message type.
    """
    return pus_tm_packet(
        HOUSEKEEPING_APID,
        sequence_count,
        service=HOUSEKEEPING_SERVICE,
        subtype=HOUSEKEEPING_REPORT,
        message_counter=sequence_count,
        utc=utc,
        source_data=source_data(sample),
    )
