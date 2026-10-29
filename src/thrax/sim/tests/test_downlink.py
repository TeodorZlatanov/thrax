import json
import struct
import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from thrax.element_sets.store import ElementSetStore
from thrax.sim.app import create_app
from thrax.sim.downlink import Downlink
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import PowerFigures
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.recorded_orbit import RECORDED_EPOCH, store_recorded_element_set
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import load_spacecraft_model

FIGURES = PowerFigures.from_model(load_spacecraft_model().power)
LIVE_MISSION_START = datetime(2026, 5, 3, tzinfo=UTC)
NOW = RECORDED_EPOCH.replace(microsecond=0) + timedelta(hours=1)


class FakeFrameLink:
    """Keeps every Frame the transmitter sends."""

    def __init__(self) -> None:
        self.frames: list[bytes] = []

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def send(self, frame: bytes) -> bool:
        self.frames.append(frame)
        return True


def housekeeping_of(frame: bytes) -> tuple:
    """The frame counter, packet sequence count, and raw Housekeeping values of a Frame."""
    sequence_count = struct.unpack(">H", frame[8:10])[0] & 0x3FFF
    return frame[3], sequence_count, struct.unpack(">BHHhHHHBIBhI", frame[25:50])


def test_each_second_sends_one_frame_with_the_next_counters(tmp_path):
    store_recorded_element_set(tmp_path)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=80.0, at=NOW, frames_sent=41, packets_sent=41),
        figures=FIGURES,
        true_position=TruePosition(ElementSetStore(tmp_path)),
    )
    link = FakeFrameLink()
    downlink = Downlink(
        spacecraft, link.send, live_mission_start=LIVE_MISSION_START, transmit_power_dbm=30.0
    )

    for second in range(1, 4):
        downlink.transmit(NOW + timedelta(seconds=second))

    decoded = [housekeeping_of(frame) for frame in link.frames]
    assert [frame_count for frame_count, _, _ in decoded] == [42, 43, 44]
    assert [sequence for _, sequence, _ in decoded] == [42, 43, 44]
    assert [values[11] for _, _, values in decoded] == [42, 43, 44]
    uptime = int((NOW + timedelta(seconds=3) - LIVE_MISSION_START).total_seconds())
    assert decoded[-1][2][8] == uptime
    assert decoded[-1][2][10] == 300


def test_the_running_simulator_transmits_on_each_tick_and_saves_the_counters(tmp_path):
    state, orbit_data = tmp_path / "state", tmp_path / "orbit-data"
    state.mkdir()
    orbit_data.mkdir()
    store_recorded_element_set(orbit_data)
    link = FakeFrameLink()
    app = create_app(
        state_folder=state,
        orbit_data_folder=orbit_data,
        now=lambda: datetime.now(UTC),
        frame_link=link,
        transmit_every=timedelta(seconds=0.05),
    )

    with TestClient(app):
        deadline = time.monotonic() + 2
        while len(link.frames) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)

    counts = [frame[3] for frame in link.frames]
    assert len(counts) >= 3
    assert counts == list(range(1, len(counts) + 1))
    saved = json.loads((state / "onboard-state.json").read_text())
    assert saved["frames_sent"] == saved["packets_sent"] == len(counts)
