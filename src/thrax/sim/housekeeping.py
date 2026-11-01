"""BALKAN-2-SIM's Housekeeping packet: PUS-C service 3, subtype 25, structure 1.

Each Telemetry parameter goes down as a raw integer. The XTCE database (`src/yamcs/`) holds the
same layout and the calibrations back to engineering units; the `yamcs` tests check the two agree.
"""

import struct
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum

from thrax.sim.ccsds import from_gps_seconds, gps_seconds, pus_tm_packet
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.rotation import IDENTITY, ZERO, Quaternion, Vec3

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


class HeaterMode(IntEnum):
    """Whether the thermostat runs the battery heater (AUTO) or keeps it off (OFF)."""

    AUTO = 1
    OFF = 2


class HeaterState(IntEnum):
    """Whether the battery heater is on."""

    OFF = 0
    ON = 1


class ImagerState(IntEnum):
    """Whether the imager is taking a scene."""

    IDLE = 0
    CAPTURING = 1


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
    adcs_mode: AdcsMode | None = None
    """None only in a sample recorded before attitude, whose raw value is 0."""
    quaternion: Quaternion = IDENTITY
    """From TEME to the body, scalar first."""
    body_rate_deg_s: Vec3 = ZERO
    wheel_speed_rpm: Vec3 = ZERO
    pointing_error_deg: float = 0.0
    sun_angle_deg: float = 0.0
    """Between +Z, the solar arrays' normal, and the Sun."""
    onboard_computer_load_w: float = 0.0
    adcs_load_w: float = 0.0
    uhf_radio_load_w: float = 0.0
    heater_load_w: float = 0.0
    battery_temperature_c: float = 0.0
    onboard_computer_temperature_c: float = 0.0
    solar_array_temperature_c: float = 0.0
    structure_temperature_c: float = 0.0
    heater_mode: HeaterMode | None = None
    """None only in a sample recorded before thermal, whose raw value is 0."""
    heater: HeaterState = HeaterState.OFF
    imager: ImagerState = ImagerState.IDLE
    payload_used_mb: int = 0
    payload_fill_pct: float = 0.0
    payload_files: int = 0
    """Images in the Payload Store."""
    sband_transmitter: TransmitterState = TransmitterState.OFF
    sband_load_w: float = 0.0
    downlink_queue: int = 0
    """File Downlinks waiting behind the one under way."""


# Big-endian: structure ID, then the parameters in the order of the table in the spec.
_SOURCE_DATA = struct.Struct(
    ">BHHhHHHBIBhIBIBBH" + "BhhhhhhhhhhHH" + "HHHH" + "hhhhBB" + "BIHH" + "BH" + "B"
)
SOURCE_DATA_LENGTH = _SOURCE_DATA.size

SOURCE_DATA_LENGTH_BEFORE_ATTITUDE = 34
"""The source data before attitude, up to the Onboard store's count: a 55-octet packet."""

SOURCE_DATA_LENGTH_BEFORE_LOADS = 59
"""The source data before the loads by subsystem, up to the Sun angle: an 80-octet packet."""

SOURCE_DATA_LENGTH_BEFORE_THERMAL = 67
"""The source data before thermal, up to the heater's load: an 88-octet packet."""

SOURCE_DATA_LENGTH_BEFORE_PAYLOAD = 77
"""The source data before the payload, up to the heater: a 98-octet packet."""

SOURCE_DATA_LENGTH_BEFORE_SBAND = 86
"""The source data before S-band, up to the Payload Store's file count: a 107-octet packet."""

SOURCE_DATA_LENGTH_BEFORE_DOWNLINK_QUEUE = 89
"""The source data before the downlink queue, up to S-band's load: a 110-octet packet."""

EARLIER_SOURCE_DATA_LENGTHS = (
    SOURCE_DATA_LENGTH_BEFORE_ATTITUDE,
    SOURCE_DATA_LENGTH_BEFORE_LOADS,
    SOURCE_DATA_LENGTH_BEFORE_THERMAL,
    SOURCE_DATA_LENGTH_BEFORE_PAYLOAD,
    SOURCE_DATA_LENGTH_BEFORE_SBAND,
    SOURCE_DATA_LENGTH_BEFORE_DOWNLINK_QUEUE,
)
"""The layouts an Onboard store saved before the current one may still hold."""

QUATERNION_RESOLUTION = 1 / 32767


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
        sample.adcs_mode or 0,
        *(_raw(component, QUATERNION_RESOLUTION) for component in sample.quaternion),
        *(_raw(rate, 0.01) for rate in sample.body_rate_deg_s),
        *(round(speed) for speed in sample.wheel_speed_rpm),
        _raw(sample.pointing_error_deg, 0.01),
        _raw(sample.sun_angle_deg, 0.01),
        _raw(sample.onboard_computer_load_w, 0.01),
        _raw(sample.adcs_load_w, 0.01),
        _raw(sample.uhf_radio_load_w, 0.01),
        _raw(sample.heater_load_w, 0.01),
        _raw(sample.battery_temperature_c, 0.01),
        _raw(sample.onboard_computer_temperature_c, 0.01),
        _raw(sample.solar_array_temperature_c, 0.01),
        _raw(sample.structure_temperature_c, 0.01),
        sample.heater_mode or 0,
        sample.heater,
        sample.imager,
        sample.payload_used_mb,
        _raw(sample.payload_fill_pct, 0.01),
        sample.payload_files,
        sample.sband_transmitter,
        _raw(sample.sband_load_w, 0.01),
        sample.downlink_queue,
    )


def from_source_data(data: bytes) -> Housekeeping:
    """Return the sample `source_data` packed, to the resolution each parameter goes down at.

    Source data in an earlier layout reads with the fields it didn't have at zero.
    """
    if len(data) in EARLIER_SOURCE_DATA_LENGTHS:
        data += bytes(SOURCE_DATA_LENGTH - len(data))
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
        adcs_mode,
        q_w,
        q_x,
        q_y,
        q_z,
        rate_x,
        rate_y,
        rate_z,
        wheel_x,
        wheel_y,
        wheel_z,
        pointing_error,
        sun_angle,
        onboard_computer_load,
        adcs_load,
        uhf_radio_load,
        heater_load,
        battery_temperature,
        onboard_computer_temperature,
        solar_array_temperature,
        structure_temperature,
        heater_mode,
        heater,
        imager,
        payload_used_mb,
        payload_fill,
        payload_files,
        sband_transmitter,
        sband_load,
        downlink_queue,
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
        adcs_mode=AdcsMode(adcs_mode) if adcs_mode else None,
        quaternion=(
            q_w * QUATERNION_RESOLUTION,
            q_x * QUATERNION_RESOLUTION,
            q_y * QUATERNION_RESOLUTION,
            q_z * QUATERNION_RESOLUTION,
        ),
        body_rate_deg_s=(rate_x * 0.01, rate_y * 0.01, rate_z * 0.01),
        wheel_speed_rpm=(float(wheel_x), float(wheel_y), float(wheel_z)),
        pointing_error_deg=pointing_error * 0.01,
        sun_angle_deg=sun_angle * 0.01,
        onboard_computer_load_w=onboard_computer_load * 0.01,
        adcs_load_w=adcs_load * 0.01,
        uhf_radio_load_w=uhf_radio_load * 0.01,
        heater_load_w=heater_load * 0.01,
        battery_temperature_c=battery_temperature * 0.01,
        onboard_computer_temperature_c=onboard_computer_temperature * 0.01,
        solar_array_temperature_c=solar_array_temperature * 0.01,
        structure_temperature_c=structure_temperature * 0.01,
        heater_mode=HeaterMode(heater_mode) if heater_mode else None,
        heater=HeaterState(heater),
        imager=ImagerState(imager),
        payload_used_mb=payload_used_mb,
        payload_fill_pct=payload_fill * 0.01,
        payload_files=payload_files,
        sband_transmitter=TransmitterState(sband_transmitter),
        sband_load_w=sband_load * 0.01,
        downlink_queue=downlink_queue,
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
