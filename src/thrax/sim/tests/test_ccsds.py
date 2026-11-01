import struct
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from thrax.sim.ccsds import (
    FRAME_LENGTH,
    GPS_EPOCH,
    IDLE_APID,
    SPACECRAFT_ID,
    crc16_ccitt,
    cuc_time,
    tm_frame,
)
from thrax.sim.housekeeping import (
    HOUSEKEEPING_APID,
    HeaterMode,
    HeaterState,
    Housekeeping,
    OnboardMode,
    SafeReason,
    ScheduleState,
    TransmitterState,
    from_source_data,
    housekeeping_packet,
    source_data,
)
from thrax.sim.onboard.adcs import AdcsMode

A_SAMPLE = Housekeeping(
    state_of_charge_pct=87.25,
    battery_voltage_v=15.912,
    battery_current_a=-0.974,
    solar_input_w=0.0,
    solar_array_current_a=0.0,
    bus_load_w=15.5,
    mode=OnboardMode.NOMINAL,
    uptime_s=15_552_000,
    transmitter=TransmitterState.ON,
    transmit_power_dbm=30.0,
    packets_sent=4321,
    safe_reason=SafeReason.NONE,
    safe_since=None,
    interval_s=1,
    schedule_state=ScheduleState.ENABLED,
    store_count=2016,
    adcs_mode=AdcsMode.SUN,
    quaternion=(0.6, 0.0, -0.8, 0.0),
    body_rate_deg_s=(0.12, -0.05, 0.0),
    wheel_speed_rpm=(1234.0, -567.0, 4800.0),
    pointing_error_deg=0.37,
    sun_angle_deg=0.37,
    onboard_computer_load_w=0.4,
    adcs_load_w=1.25,
    uhf_radio_load_w=6.7,
    heater_load_w=0.0,
    battery_temperature_c=6.25,
    onboard_computer_temperature_c=-2.5,
    solar_array_temperature_c=-53.21,
    structure_temperature_c=4.07,
    heater_mode=HeaterMode.AUTO,
    heater=HeaterState.ON,
)
LAYOUT = ">BHHhHHHBIBhIBIBBH" + "BhhhhhhhhhhHH" + "HHHH" + "hhhhBB" + "BIHH" + "BH" + "B"
AT = datetime(2026, 10, 28, 7, 21, 6, 500_000, tzinfo=UTC)


def test_crc_matches_the_standard_check_value():
    # The CRC-16/CCITT-FALSE check value, the CRC of the ASCII digits 1 to 9.
    assert crc16_ccitt(b"123456789") == 0x29B1


def test_gps_time_is_18_seconds_ahead_of_utc():
    seconds, fraction = struct.unpack(">IH", cuc_time(AT))

    assert seconds == (AT.replace(microsecond=0) - GPS_EPOCH).total_seconds() + 18
    assert fraction == 0x8000


def test_times_before_2017_are_refused():
    # GPS ran 17 s ahead of UTC in 2016, so the fixed 18 s would be a second out.
    with pytest.raises(ValueError):
        cuc_time(datetime(2016, 12, 31, 23, 59, 59, tzinfo=UTC))


def test_the_frame_header_holds_what_was_put_in():
    frame = tm_frame([b"\x08\x64\xc0\x00\x00\x00\xaa"], master_count=300, virtual_count=7)

    identification, master_count, virtual_count, status = struct.unpack(">HBBH", frame[:6])
    assert len(frame) == FRAME_LENGTH
    assert identification >> 14 == 0
    assert (identification >> 4) & 0x3FF == SPACECRAFT_ID
    assert (identification >> 1) & 0b111 == 0
    assert identification & 1 == 0
    assert master_count == 300 % 256
    assert virtual_count == 7
    assert status >> 11 == 0b00011
    assert status & 0x7FF == 0


def test_the_frame_crc_covers_everything_before_it():
    frame = tm_frame([b"\x08\x64\xc0\x00\x00\x00\xaa"], master_count=0, virtual_count=0)

    assert struct.unpack(">H", frame[-2:])[0] == crc16_ccitt(frame[:-2])


def test_the_rest_of_the_frame_is_one_idle_packet():
    packet = housekeeping_packet(A_SAMPLE, sequence_count=1, utc=AT)
    frame = tm_frame([packet], master_count=0, virtual_count=0)

    idle = frame[6 + len(packet) : -2]
    first_word, _, data_length = struct.unpack(">HHH", idle[:6])
    assert first_word & 0x7FF == IDLE_APID
    assert data_length == len(idle) - 7
    assert set(idle[6:]) == {0x55}


def test_the_housekeeping_packet_headers():
    packet = housekeeping_packet(A_SAMPLE, sequence_count=16_385, utc=AT)

    first_word, second_word, data_length = struct.unpack(">HHH", packet[:6])
    pus_version, service, subtype, counter, destination = struct.unpack(">BBBHH", packet[6:13])
    assert first_word >> 13 == 0
    assert (first_word >> 12) & 1 == 0
    assert (first_word >> 11) & 1 == 1
    assert first_word & 0x7FF == HOUSEKEEPING_APID
    assert second_word >> 14 == 0b11
    assert second_word & 0x3FFF == 16_385 % 16_384
    assert data_length == len(packet) - 7
    assert pus_version >> 4 == 2
    assert (service, subtype, counter, destination) == (3, 25, 16_385, 0)
    assert packet[13:19] == cuc_time(AT)
    assert struct.unpack(">H", packet[-2:])[0] == crc16_ccitt(packet[:-2])


def test_the_housekeeping_values_go_down_as_raw_integers():
    packet = housekeeping_packet(A_SAMPLE, sequence_count=1, utc=AT)

    values = struct.unpack(LAYOUT, packet[19:-2])
    assert len(packet) == 111
    assert values == (
        1,
        8725,
        15912,
        -974,
        0,
        0,
        1550,
        1,
        15_552_000,
        1,
        300,
        4321,
        0,
        0,
        1,
        1,
        2016,
        2,
        19660,
        0,
        -26214,
        0,
        12,
        -5,
        0,
        1234,
        -567,
        4800,
        37,
        37,
        40,
        125,
        670,
        0,
        625,
        -250,
        -5321,
        407,
        1,
        1,
        0,
        0,
        0,
        0,
        0,
        0,
        0,
    )


def test_safe_mode_goes_down_with_its_reason_its_start_in_gps_seconds_and_its_interval():
    since = datetime(2026, 10, 29, 3, 14, tzinfo=UTC)
    safe = replace(
        A_SAMPLE,
        mode=OnboardMode.SAFE,
        safe_reason=SafeReason.WATCHDOG,
        safe_since=since,
        interval_s=10,
    )

    values = struct.unpack(LAYOUT, housekeeping_packet(safe, sequence_count=1, utc=AT)[19:-2])

    assert values[7] == 2
    assert values[12:17] == (2, struct.unpack(">I", cuc_time(since)[:4])[0], 10, 1, 2016)


@pytest.mark.parametrize(("count", "expected"), [(255, 255), (256, 0), (257, 1)])
def test_frame_counters_roll_over_at_256(count, expected):
    frame = tm_frame([b"\x08\x64\xc0\x00\x00\x00\xaa"], master_count=count, virtual_count=count)

    assert frame[2] == frame[3] == expected


def test_a_sample_goes_through_the_source_data_and_back_to_its_resolution():
    assert from_source_data(source_data(A_SAMPLE)) == replace(
        A_SAMPLE, quaternion=(19660 / 32767, 0.0, -26214 / 32767, 0.0)
    )


def test_source_data_from_before_attitude_reads_with_the_attitude_at_zero():
    before = source_data(A_SAMPLE)[:34]

    sample = from_source_data(before)

    assert sample.store_count == 2016
    assert sample.adcs_mode is None
    assert sample.quaternion == (0.0, 0.0, 0.0, 0.0)
    assert sample.wheel_speed_rpm == (0.0, 0.0, 0.0)
    assert sample.adcs_load_w == 0.0


def test_source_data_from_before_thermal_reads_with_the_temperatures_at_zero():
    before = source_data(A_SAMPLE)[:67]

    sample = from_source_data(before)

    assert sample.adcs_load_w == pytest.approx(1.25)
    assert (
        sample.battery_temperature_c,
        sample.onboard_computer_temperature_c,
        sample.solar_array_temperature_c,
        sample.structure_temperature_c,
    ) == (0.0, 0.0, 0.0, 0.0)
    assert (sample.heater_mode, sample.heater) == (None, HeaterState.OFF)


def test_source_data_from_before_the_loads_reads_with_the_loads_at_zero():
    before = source_data(A_SAMPLE)[:59]

    sample = from_source_data(before)

    assert sample.sun_angle_deg == pytest.approx(0.37)
    assert sample.wheel_speed_rpm == (1234.0, -567.0, 4800.0)
    assert (
        sample.onboard_computer_load_w,
        sample.adcs_load_w,
        sample.uhf_radio_load_w,
        sample.heater_load_w,
    ) == (0.0, 0.0, 0.0, 0.0)
