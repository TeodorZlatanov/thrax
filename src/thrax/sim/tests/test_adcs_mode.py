"""ADCS_MODE, fed to the Onboard Software as Yamcs sent it, and safe mode's hold on the ADCS."""

from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.housekeeping import SafeReason
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.software import FailureReason, OnboardSoftware, SoftwareState
from thrax.sim.tests.onboard import Charged, onboard_software
from thrax.sim.tests.recorded_adcs import (
    ADCS_MODE_DETUMBLE,
    ADCS_MODE_NADIR,
    ADCS_MODE_SUN,
    TIME_TAGGED_NADIR,
    TIME_TAGGED_NADIR_AT,
)
from thrax.sim.tests.recorded_commands import SET_MODE_NOMINAL
from thrax.sim.tests.recorded_ping import with_packet

AT = datetime(2026, 10, 30, 13, 0, tzinfo=UTC)


def subtypes(software: OnboardSoftware) -> list[tuple[int, bytes]]:
    return [(report.subtype, report.source_data) for report in software.take_reports(10_000)]


@pytest.mark.parametrize(
    ("frame", "mode"),
    [
        (ADCS_MODE_DETUMBLE, AdcsMode.DETUMBLE),
        (ADCS_MODE_SUN, AdcsMode.SUN),
        (ADCS_MODE_NADIR, AdcsMode.NADIR),
    ],
)
def test_adcs_mode_sets_the_mode_sent_and_completes(frame, mode):
    software = onboard_software(
        SoftwareState(adcs_mode=AdcsMode.SUN if mode is not AdcsMode.SUN else AdcsMode.NADIR)
    )

    software.receive(frame, AT)

    assert software.state.adcs_mode is mode
    assert [subtype for subtype, _ in subtypes(software)] == [1, 7]


@pytest.mark.parametrize("value", [0, 4])
def test_an_adcs_mode_out_of_range_is_refused(value):
    packet = bytearray(ADCS_MODE_SUN[5:-2])
    packet[13] = value
    software = onboard_software()

    software.receive(with_packet(ADCS_MODE_SUN, bytes(packet)), AT)

    [(subtype, data)] = subtypes(software)
    assert (subtype, data[-1]) == (2, FailureReason.ARGUMENT_OUT_OF_RANGE)
    assert software.state.adcs_mode is AdcsMode.SUN


def test_safe_mode_switches_the_adcs_to_sun():
    software = onboard_software(SoftwareState(adcs_mode=AdcsMode.NADIR))

    software.enter_safe_mode(SafeReason.LOW_CHARGE, AT)

    assert software.state.adcs_mode is AdcsMode.SUN


def test_in_safe_mode_nadir_is_refused_and_detumble_and_sun_are_allowed():
    software = onboard_software()
    software.enter_safe_mode(SafeReason.COMMANDED, AT)

    software.receive(ADCS_MODE_NADIR, AT)
    [(subtype, data)] = subtypes(software)
    assert (subtype, data[-1]) == (2, FailureReason.NOT_ALLOWED_IN_SAFE_MODE)
    assert software.state.adcs_mode is AdcsMode.SUN

    software.receive(ADCS_MODE_DETUMBLE, AT)
    assert software.state.adcs_mode is AdcsMode.DETUMBLE
    software.receive(ADCS_MODE_SUN, AT)
    assert software.state.adcs_mode is AdcsMode.SUN


def test_back_in_nominal_the_adcs_stays_in_its_mode_and_nadir_is_allowed():
    software = onboard_software()
    software.enter_safe_mode(SafeReason.COMMANDED, AT)

    software.receive(SET_MODE_NOMINAL, AT)
    assert software.state.adcs_mode is AdcsMode.SUN
    software.receive(ADCS_MODE_NADIR, AT)

    assert software.state.adcs_mode is AdcsMode.NADIR


def test_a_time_tagged_adcs_mode_runs_at_its_time():
    software = onboard_software()
    software.receive(TIME_TAGGED_NADIR, AT)
    assert len(software.state.schedule) == 1

    software.tick(TIME_TAGGED_NADIR_AT - timedelta(seconds=1), Charged())
    assert software.state.adcs_mode is AdcsMode.SUN
    software.tick(TIME_TAGGED_NADIR_AT, Charged())

    assert software.state.adcs_mode is AdcsMode.NADIR
