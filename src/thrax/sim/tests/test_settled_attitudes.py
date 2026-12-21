"""The Simulator settles where Flight Dynamics expects it: both are held to one recorded file."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from thrax.pointing.law import AdcsMode
from thrax.sim.catch_up import catch_up
from thrax.sim.onboard.software import SoftwareState
from thrax.sim.onboard.target import GroundTarget
from thrax.sim.tests.flight import Flight, pointed
from thrax.sim.tests.recorded_payload import TIME_TAGGED_IMG_CAPTURE_PAN

SETTLED = json.loads(
    (Path(__file__).parents[2] / "pointing/tests/data/settled-attitudes.json").read_text()
)
AT = datetime.fromisoformat(SETTLED["utc"])
"""A minute before the recorded time-tagged IMG_CAPTURE, so NADIR has turned along its track."""


def settled(folder, mode: str) -> tuple[float, ...]:
    """The quaternion the catch-up settles in at `AT`, after ten minutes in `mode`."""
    adcs_mode = AdcsMode.NADIR if mode.startswith("nadir") else AdcsMode[mode.upper()]
    start = AT - timedelta(minutes=10)
    flight = Flight(
        folder,
        pointed(AdcsMode.SUN, at=start),
        SoftwareState(adcs_mode=adcs_mode, target=GroundTarget(**SETTLED["place"])),
        start=start,
    )
    if mode == "nadir_along_track":
        flight.software.receive(TIME_TAGGED_IMG_CAPTURE_PAN, start)
    catch_up(flight.spacecraft, flight.software, AT)
    return flight.spacecraft.state.attitude.quaternion


@pytest.mark.parametrize("mode", SETTLED["attitudes"])
def test_the_catch_up_settles_in_the_recorded_attitudes(tmp_path, mode):
    assert settled(tmp_path, mode) == pytest.approx(SETTLED["attitudes"][mode], abs=1e-6)
