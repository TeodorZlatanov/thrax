"""BALKAN-2-SIM's Housekeeping packet: PUS-C service 3, subtype 25, structure 1.

Each Telemetry parameter goes down as a raw integer. The XTCE database (`src/yamcs/`) holds the
same layout and the calibrations back to engineering units; the `yamcs` tests check the two agree.
"""

import struct
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum

from thrax.sim.ccsds import from_gps_seconds, gps_seconds, pus_tm_packet

HOUSEKEEPING_APID = 100
"""Thrax assumption: BALKAN-2's real APIDs aren't published."""

HOUSEKEEPING_SERVICE = 3
HOUSEKEEPING_REPORT = 25
STRUCTURE_ID = 1


class OnboardMode(IntEnum):
    """The Onboard Software's Mode."""

    NOMINAL = 1
    SAFE = 2


class SafeReason(IntEnum):
    """Why BALKAN-2-SIM entered safe mode; NONE while it is NOMINAL."""

    NONE = 0
    LOW_CHARGE = 1
    WATCHDOG = 2
    COMMANDED = 3


class ScheduleState(IntEnum):
    """Whether the Onboard Schedule runs its entries; SUSPENDED from safe mode until enabled."""

    ENABLED = 1
    DISABLED = 2
    SUSPENDED = 3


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
    safe_reason: SafeReason
    safe_since: datetime | None
    """None while NOMINAL."""
    interval_s: int
    """How often Housekeeping comes down."""
    schedule_state: ScheduleState
    store_count: int
    """Samples in the Onboard store."""


# Big-endian: structure ID, then the parameters in the order of the table in the spec.
_SOURCE_DATA = struct.Struct(">BHHhHHHBIBhIBIBBH")
SOURCE_DATA_LENGTH = _SOURCE_DATA.size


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
        sample.safe_reason,
        gps_seconds(sample.safe_since) if sample.safe_since else 0,
        sample.interval_s,
        sample.schedule_state,
        sample.store_count,
    )


def from_source_data(data: bytes) -> Housekeeping:
    """Return the sample `source_data` packed, to the resolution each parameter goes down at."""
    (
        _structure,
        state_of_charge,
        battery_voltage,
        battery_current,
        solar_input,
        solar_array_current,
        bus_load,
        mode,
        uptime_s,
        transmitter,
        transmit_power,
        packets_sent,
        safe_reason,
        safe_since,
        interval_s,
        schedule_state,
        store_count,
    ) = _SOURCE_DATA.unpack(data)
    return Housekeeping(
        state_of_charge_pct=state_of_charge * 0.01,
        battery_voltage_v=battery_voltage * 0.001,
        battery_current_a=battery_current * 0.001,
        solar_input_w=solar_input * 0.01,
        solar_array_current_a=solar_array_current * 0.001,
        bus_load_w=bus_load * 0.01,
        mode=OnboardMode(mode),
        uptime_s=uptime_s,
        transmitter=TransmitterState(transmitter),
        transmit_power_dbm=transmit_power * 0.1,
        packets_sent=packets_sent,
        safe_reason=SafeReason(safe_reason),
        safe_since=from_gps_seconds(safe_since) if safe_since else None,
        interval_s=interval_s,
        schedule_state=ScheduleState(schedule_state),
        store_count=store_count,
    )


def housekeeping_packet(sample: Housekeeping, *, sequence_count: int, utc: datetime) -> bytes:
    """Return the Housekeeping packet for `sample`, timed `utc`.

    The sequence count also serves as the PUS message type counter, as for every packet on this
    APID.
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
