"""HEATER, fed to the Onboard Software as Yamcs sent it, and safe mode's hold on the heater."""

from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.housekeeping import HeaterMode, SafeReason
from thrax.sim.onboard.software import FailureReason, OnboardSoftware, SoftwareState
from thrax.sim.tests.onboard import Charged, onboard_software
from thrax.sim.tests.recorded_commands import SET_MODE_NOMINAL
from thrax.sim.tests.recorded_heater import (
    HEATER_AUTO,
    HEATER_OFF,
    TIME_TAGGED_HEATER_OFF,
    TIME_TAGGED_HEATER_OFF_AT,
)
from thrax.sim.tests.recorded_ping import with_packet

AT = datetime(2026, 10, 30, 13, 0, tzinfo=UTC)


class Cold(Charged):
    battery_temperature_c = -3.0


def subtypes(software: OnboardSoftware) -> list[tuple[int, bytes]]:
    return [(report.subtype, report.source_data) for report in software.take_reports(10_000)]


@pytest.mark.parametrize(
    ("frame", "before", "after"),
    [(HEATER_OFF, HeaterMode.AUTO, HeaterMode.OFF), (HEATER_AUTO, HeaterMode.OFF, HeaterMode.AUTO)],
)
def test_heater_sets_the_setting_sent_and_completes(frame, before, after):
    software = onboard_software(SoftwareState(heater_mode=before))

    software.receive(frame, AT)

    assert software.state.heater_mode is after
    assert [subtype for subtype, _ in subtypes(software)] == [1, 7]


def test_heater_off_switches_a_running_heater_off_on_the_next_tick():
    software = onboard_software(SoftwareState(heater_on=True))

    software.receive(HEATER_OFF, AT)
    software.tick(AT + timedelta(seconds=1), Cold())

    assert not software.heater_on


def test_heater_auto_lets_the_thermostat_switch_a_cold_battery_on():
    software = onboard_software(SoftwareState(heater_mode=HeaterMode.OFF))

    software.receive(HEATER_AUTO, AT)
    software.tick(AT + timedelta(seconds=1), Cold())

    assert software.heater_on


@pytest.mark.parametrize("value", [0, 3])
def test_a_heater_setting_out_of_range_is_refused(value):
    packet = bytearray(HEATER_AUTO[5:-2])
    packet[13] = value
    software = onboard_software()

    software.receive(with_packet(HEATER_AUTO, bytes(packet)), AT)

    [(subtype, data)] = subtypes(software)
    assert (subtype, data[-1]) == (2, FailureReason.ARGUMENT_OUT_OF_RANGE)
    assert software.state.heater_mode is HeaterMode.AUTO


def test_in_safe_mode_off_is_refused_and_auto_is_allowed():
    software = onboard_software()
    software.enter_safe_mode(SafeReason.COMMANDED, AT)

    software.receive(HEATER_OFF, AT)
    [(subtype, data)] = subtypes(software)
    assert (subtype, data[-1]) == (2, FailureReason.NOT_ALLOWED_IN_SAFE_MODE)
    assert software.state.heater_mode is HeaterMode.AUTO

    software.receive(HEATER_AUTO, AT)
    assert [subtype for subtype, _ in subtypes(software)] == [1, 7]


def test_back_in_nominal_off_is_allowed():
    software = onboard_software()
    software.enter_safe_mode(SafeReason.COMMANDED, AT)
    software.receive(SET_MODE_NOMINAL, AT)

    software.receive(HEATER_OFF, AT)

    assert software.state.heater_mode is HeaterMode.OFF


def test_a_time_tagged_heater_off_runs_at_its_time():
    software = onboard_software()
    software.receive(TIME_TAGGED_HEATER_OFF, AT)
    assert len(software.state.schedule) == 1

    software.tick(TIME_TAGGED_HEATER_OFF_AT - timedelta(seconds=1), Charged())
    assert software.state.heater_mode is HeaterMode.AUTO
    software.tick(TIME_TAGGED_HEATER_OFF_AT, Charged())

    assert software.state.heater_mode is HeaterMode.OFF
