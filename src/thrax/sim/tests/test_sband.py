from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.downlink import loads_of
from thrax.sim.housekeeping import TransmitterState
from thrax.sim.onboard.software import FailureReason, HousekeepingDue, OnboardSoftware
from thrax.sim.power import Loads, PowerFigures
from thrax.sim.tests.onboard import Charged, onboard_software
from thrax.sim.tests.recorded_commands import SET_MODE_SAFE
from thrax.sim.tests.recorded_sband import (
    SBAND_TX_OFF,
    SBAND_TX_ON,
    TIME_TAGGED_SBAND_TX_ON,
    TIME_TAGGED_SBAND_TX_ON_AT,
)
from thrax.spacecraft_model.figures import load_spacecraft_model

AT = datetime(2026, 11, 1, 14, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)


def refusal(software: OnboardSoftware) -> int | None:
    failures = [
        report.source_data[-1] for report in software.take_reports(10_000) if report.subtype == 2
    ]
    return failures[0] if failures else None


def housekeeping(software: OnboardSoftware, at: datetime):
    software.tick(at, Charged())
    [sample] = [each for each in software.take_packets(10_000) if isinstance(each, HousekeepingDue)]
    return sample.sample


def test_sband_tx_on_and_off_switch_the_transmitter_and_housekeeping_shows_it():
    software = onboard_software()

    software.receive(SBAND_TX_ON, AT)
    on = (
        software.sband_on,
        loads_of(software).sband_on,
        housekeeping(software, AT).sband_transmitter,
    )
    software.receive(SBAND_TX_OFF, AT + MINUTE)
    off = (software.sband_on, housekeeping(software, AT + MINUTE).sband_transmitter)

    assert on == (True, True, TransmitterState.ON)
    assert off == (False, TransmitterState.OFF)


def test_the_transmitter_switches_itself_off_15_minutes_after_on():
    software = onboard_software()
    software.receive(SBAND_TX_ON, AT)

    software.tick(AT + 15 * MINUTE - timedelta(seconds=1), Charged())
    still_on = software.sband_on
    software.tick(AT + 15 * MINUTE, Charged())

    assert (still_on, software.sband_on) == (True, False)


def test_on_again_starts_the_timeout_again():
    software = onboard_software()
    software.receive(SBAND_TX_ON, AT)
    software.receive(SBAND_TX_ON, AT + 10 * MINUTE)

    software.tick(AT + 20 * MINUTE, Charged())

    assert software.sband_on


def test_a_time_tagged_on_runs_at_its_time():
    software = onboard_software()
    software.receive(TIME_TAGGED_SBAND_TX_ON, TIME_TAGGED_SBAND_TX_ON_AT - timedelta(hours=1))

    software.tick(TIME_TAGGED_SBAND_TX_ON_AT - timedelta(seconds=1), Charged())
    before = software.sband_on
    software.tick(TIME_TAGGED_SBAND_TX_ON_AT, Charged())

    assert (before, software.sband_on) == (False, True)


def test_safe_mode_switches_it_off_and_refuses_on():
    software = onboard_software()
    software.receive(SBAND_TX_ON, AT)
    software.take_reports(10_000)

    software.receive(SET_MODE_SAFE, AT + MINUTE)
    software.take_reports(10_000)
    off = software.sband_on
    software.receive(SBAND_TX_ON, AT + 2 * MINUTE)

    assert off is False
    assert refusal(software) == FailureReason.NOT_ALLOWED_IN_SAFE_MODE


@pytest.fixture
def figures() -> PowerFigures:
    return PowerFigures.from_model(load_spacecraft_model().power)


def test_while_on_the_bus_load_is_8_w_higher(figures):
    idle = Loads(platform_safe=False, transmitter_on=False)

    rise = figures.load_w(replace(idle, sband_on=True)) - figures.load_w(idle)

    assert rise == pytest.approx(8.0)
