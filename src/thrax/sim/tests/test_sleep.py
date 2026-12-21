"""The computer asleep while the Simulator runs: the clock goes on, and the process doesn't."""

import math
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from thrax.pointing.law import AdcsMode
from thrax.pointing.rotation import angle_between, norm, scale
from thrax.sim.app import create_app
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard_state import OnboardState, OnboardStateStore
from thrax.sim.tests.flight import NOW, pointed
from thrax.sim.tests.onboard import COLD, TUMBLING
from thrax.sim.tests.recorded_orbit import store_recorded_element_set

ASLEEP = timedelta(minutes=47)


class Computer:
    """A computer's clock, which goes on while the computer sleeps."""

    def __init__(self) -> None:
        """Start at the flight's own time."""
        self._started = time.monotonic()
        self._slept = timedelta()

    def now(self) -> datetime:
        """Return the time now."""
        return NOW + timedelta(seconds=time.monotonic() - self._started) + self._slept

    def sleep(self, slept: timedelta) -> None:
        """Wake `slept` later, with nothing run in between."""
        self._slept += slept


@pytest.fixture
def folders(tmp_path) -> tuple[Path, Path]:
    """A spacecraft settled in NADIR, and its orbit."""
    state, orbit_data = tmp_path / "state", tmp_path / "orbit-data"
    state.mkdir()
    orbit_data.mkdir()
    store_recorded_element_set(orbit_data)
    OnboardStateStore(state).save(
        OnboardState(
            energy_wh=99.0,
            at=NOW,
            frames_sent=0,
            packets_sent=0,
            software=SoftwareState(adcs_mode=AdcsMode.NADIR, last_valid_command=NOW),
            attitude=pointed(AdcsMode.NADIR),
            temperatures=COLD,
        )
    )
    return state, orbit_data


def flown_through_sleep(
    folders, *, transmit_every: float, save_every: float
) -> tuple[OnboardState, float]:
    """Run, sleep 47 minutes and run on; return the state saved and how far -Z was off nadir."""
    state, orbit_data = folders
    computer = Computer()
    app = create_app(
        state_folder=state,
        orbit_data_folder=orbit_data,
        now=computer.now,
        transmit_every=timedelta(seconds=transmit_every),
        save_every=timedelta(seconds=save_every),
    )
    with TestClient(app) as client:
        time.sleep(0.15)
        computer.sleep(ASLEEP)
        time.sleep(0.4)
        position = client.get("/position").json()
    saved = OnboardStateStore(state).load_or_start_full(
        computer.now(), full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    )
    down = scale(tuple(position["teme_km"]), -1)
    return saved, math.degrees(angle_between(tuple(position["imager_axis_teme"]), down))


# The first to run after waking is a tick, or a save.
@pytest.mark.parametrize(("transmit_every", "save_every"), [(0.05, 60), (60, 0.05)])
def test_a_spacecraft_in_nadir_is_still_there_after_the_computer_slept(
    folders, transmit_every, save_every
):
    woken, off_nadir_deg = flown_through_sleep(
        folders, transmit_every=transmit_every, save_every=save_every
    )

    assert woken.at >= NOW + ASLEEP
    assert woken.software.adcs_mode is AdcsMode.NADIR
    assert math.degrees(norm(woken.attitude.body_rate_rad_s)) < 0.1
    assert off_nadir_deg < 0.5


def test_the_onboard_store_recorded_every_minute_of_the_sleep(folders):
    woken, _ = flown_through_sleep(folders, transmit_every=0.05, save_every=60)

    recorded = [sample.onboard_time for sample in woken.software.store]
    first = NOW.replace(second=0) + timedelta(minutes=1)
    assert recorded == [first + timedelta(minutes=minute) for minute in range(47)]
