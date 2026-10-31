"""The Scenario clock: paused or at 1x, 10x or 60x, and held at 1x from each AOS to its LOS."""

from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.scenario_clock import PassWindow, ScenarioClock

REAL_START = datetime(2026, 10, 31, 10, 0, tzinfo=UTC)
EPOCH = datetime(2026, 10, 29, 23, 40, tzinfo=UTC)


class RealTime:
    """Real UTC that a test moves by hand."""

    def __init__(self) -> None:
        self.at = REAL_START

    def __call__(self) -> datetime:
        return self.at

    def wait(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)


@pytest.fixture
def real() -> RealTime:
    return RealTime()


def minutes(count: float) -> timedelta:
    return timedelta(minutes=count)


def test_a_run_starts_at_its_epoch_at_1x(real):
    clock = ScenarioClock(EPOCH, real_now=real)
    real.wait(90)

    assert clock.now() == EPOCH + timedelta(seconds=90)
    assert clock.reading().speed == 1


@pytest.mark.parametrize("speed", [1, 10, 60])
def test_each_speed_runs_that_many_scenario_seconds_a_second(real, speed):
    clock = ScenarioClock(EPOCH, real_now=real)
    clock.set(speed=speed, paused=False)
    real.wait(30)

    assert clock.now() == EPOCH + timedelta(seconds=30 * speed)


def test_pause_holds_the_time_and_resume_goes_on_at_the_chosen_speed(real):
    clock = ScenarioClock(EPOCH, real_now=real)
    clock.set(speed=60, paused=False)
    real.wait(10)
    clock.set(speed=60, paused=True)
    real.wait(600)

    assert clock.now() == EPOCH + minutes(10)
    assert (clock.reading().paused, clock.reading().speed_in_force) == (True, 0)

    clock.set(speed=60, paused=False)
    real.wait(1)

    assert clock.now() == EPOCH + minutes(11)


def test_a_pass_holds_the_clock_at_1x_from_aos_exactly_and_lets_go_at_los(real):
    clock = ScenarioClock(EPOCH, real_now=real)
    aos = EPOCH + minutes(30)
    clock.set_windows([PassWindow(aos=aos, los=aos + minutes(10))])
    clock.set(speed=60, paused=False)

    real.wait(30)
    assert clock.now() == aos
    assert clock.reading().held

    real.wait(5 * 60)
    assert clock.now() == aos + minutes(5)
    assert (clock.reading().speed, clock.reading().speed_in_force) == (60, 1)

    real.wait(5 * 60 + 2)
    assert clock.now() == aos + minutes(12)
    assert not clock.reading().held
    assert clock.reading().speed_in_force == 60


def test_a_long_wait_crosses_several_passes_each_at_1x(real):
    clock = ScenarioClock(EPOCH, real_now=real)
    first = EPOCH + minutes(60)
    second = EPOCH + minutes(160)
    clock.set_windows(
        [
            PassWindow(aos=second, los=second + minutes(8)),
            PassWindow(aos=first, los=first + minutes(10)),
        ]
    )
    clock.set(speed=60, paused=False)
    # In real seconds: 60 to the first AOS, 600 held, 90 to the second, 480 held, then 60 more.
    real.wait(60 + 600 + 90 + 480 + 60)

    assert clock.now() == second + minutes(8 + 60)


def test_windows_already_over_change_nothing(real):
    clock = ScenarioClock(EPOCH, real_now=real)
    clock.set_windows([PassWindow(aos=EPOCH - minutes(20), los=EPOCH - minutes(10))])
    clock.set(speed=10, paused=False)
    real.wait(6)

    assert clock.now() == EPOCH + minutes(1)


def test_the_real_wait_until_a_scenario_time_counts_the_hold(real):
    clock = ScenarioClock(EPOCH, real_now=real)
    aos = EPOCH + minutes(1)
    clock.set_windows([PassWindow(aos=aos, los=aos + minutes(1))])
    clock.set(speed=60, paused=False)

    assert clock.real_seconds_until(EPOCH + timedelta(seconds=30)) == pytest.approx(0.5)
    assert clock.real_seconds_until(aos + timedelta(seconds=30)) == pytest.approx(31)
    assert clock.real_seconds_until(aos + minutes(2)) == pytest.approx(62)
    assert clock.real_seconds_until(EPOCH - minutes(1)) == 0

    clock.set(speed=60, paused=True)
    assert clock.real_seconds_until(aos) is None
