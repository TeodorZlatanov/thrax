import json
import socket
import struct
import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from thrax.element_sets.store import ElementSetStore
from thrax.sim.app import create_app
from thrax.sim.ccsds import cuc_time
from thrax.sim.downlink import Downlink
from thrax.sim.onboard.software import OnboardSoftware, SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import PowerFigures
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.tests.onboard import ATTITUDE, THERMAL, Charged, onboard_software
from thrax.sim.tests.recorded_commands import TX_ON
from thrax.sim.tests.recorded_orbit import RECORDED_EPOCH, store_recorded_element_set
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME
from thrax.sim.tests.recorded_store import DUMP, DUMP_FROM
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
    return frame[3], sequence_count, struct.unpack(">BHHhHHHBIBhIBIB", frame[25:56])


def test_each_second_sends_one_frame_with_the_next_counters(tmp_path):
    store_recorded_element_set(tmp_path)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=80.0, at=NOW, frames_sent=41, packets_sent=41),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(tmp_path)),
    )
    link = FakeFrameLink()
    downlink = Downlink(
        spacecraft,
        onboard_software(),
        link.send,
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


def packets_in(frame: bytes) -> list[tuple[int, int, int]]:
    """The (sequence count, service, subtype) of each non-idle packet in a Frame, in order."""
    found, at = [], 6
    while at < len(frame) - 2:
        first_word, second_word, data_length = struct.unpack(">HHH", frame[at : at + 6])
        if first_word & 0x7FF == 0x7FF:
            break
        found.append((second_word & 0x3FFF, frame[at + 7], frame[at + 8]))
        at += 6 + data_length + 1
    return found


def downlink_with(tmp_path, software: OnboardSoftware, link: FakeFrameLink) -> Downlink:
    store_recorded_element_set(tmp_path)
    spacecraft = Spacecraft(
        OnboardState(energy_wh=80.0, at=NOW, frames_sent=41, packets_sent=41),
        figures=FIGURES,
        attitude=ATTITUDE,
        thermal=THERMAL,
        true_position=TruePosition(ElementSetStore(tmp_path)),
    )
    return Downlink(spacecraft, software, link.send)


def test_waiting_reports_follow_housekeeping_in_the_same_frame(tmp_path):
    software, link = (
        onboard_software(),
        FakeFrameLink(),
    )
    downlink = downlink_with(tmp_path, software, link)
    software.receive(RECORDED_PING_FRAME, NOW)

    downlink.transmit(NOW + timedelta(seconds=1))
    downlink.transmit(NOW + timedelta(seconds=2))

    first, second = (packets_in(frame) for frame in link.frames)
    assert first == [(42, 3, 25), (43, 1, 1), (44, 17, 2), (45, 1, 7)]
    assert second == [(46, 3, 25)]
    assert housekeeping_of(link.frames[1])[2][11] == 46


def test_reports_that_dont_fit_wait_for_the_next_frame(tmp_path):
    software, link = (
        onboard_software(),
        FakeFrameLink(),
    )
    downlink = downlink_with(tmp_path, software, link)
    for _ in range(4):
        software.receive(RECORDED_PING_FRAME, NOW)

    downlink.transmit(NOW + timedelta(seconds=1))
    downlink.transmit(NOW + timedelta(seconds=2))
    downlink.transmit(NOW + timedelta(seconds=3))

    first, second, third = (packets_in(frame) for frame in link.frames)
    # 248 octets, less Housekeeping's 111 and 7 for the idle packet, hold five 25-octet reports.
    assert len(first) == 1 + 5
    assert len(second) == 1 + 5
    assert len(third) == 1 + 2
    assert [packet[0] for packet in first + second + third] == list(range(42, 42 + 15))


def test_the_running_simulator_answers_a_command_frame_in_its_next_frames(tmp_path):
    state, orbit_data = tmp_path / "state", tmp_path / "orbit-data"
    state.mkdir()
    orbit_data.mkdir()
    store_recorded_element_set(orbit_data)
    link = FakeFrameLink()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = create_app(
        state_folder=state,
        orbit_data_folder=orbit_data,
        now=lambda: datetime.now(UTC),
        frame_link=link,
        commands_port=port,
        transmit_every=timedelta(seconds=0.05),
    )

    with TestClient(app):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ground_station:
            ground_station.sendto(RECORDED_PING_FRAME, ("127.0.0.1", port))
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not any(
            packet[1:] == (17, 2) for frame in link.frames for packet in packets_in(frame)
        ):
            time.sleep(0.01)

    sent = [packet[1:] for frame in link.frames for packet in packets_in(frame)]
    reports = [packet for packet in sent if packet != (3, 25)]
    assert reports == [(1, 1), (17, 2), (1, 7)]


def recorded_from(start: datetime, minutes: int, *, transmitter_on: bool = True) -> OnboardSoftware:
    """An Onboard Software that recorded `minutes` whole minutes from `start`."""
    software = onboard_software(SoftwareState(transmitter_on=transmitter_on))
    for minute in range(minutes):
        software.tick(start + timedelta(minutes=minute), Charged())
    software.take_packets(10_000)
    return software


def channel_and_counts(frame: bytes) -> tuple[int, int, int]:
    """A Frame's virtual channel, master channel Frame count and virtual channel Frame count."""
    return (frame[1] >> 1) & 0b111, frame[2], frame[3]


def test_a_dump_sends_two_packets_a_second_on_its_own_channel_beside_the_live_frame(tmp_path):
    software, link = recorded_from(DUMP_FROM, 6), FakeFrameLink()
    downlink = downlink_with(tmp_path, software, link)
    software.receive(DUMP, NOW)

    downlink.transmit(NOW + timedelta(seconds=1))
    downlink.transmit(NOW + timedelta(seconds=2))

    assert [channel_and_counts(frame) for frame in link.frames] == [
        (0, 42, 42),
        (1, 43, 1),
        (0, 44, 43),
        (1, 45, 2),
    ]
    live, dumped = link.frames[:2]
    assert packets_in(live) == [(42, 3, 25), (43, 1, 1), (44, 1, 7)]
    # Three 88-octet packets would overfill a Frame's 248 octets with its idle packet.
    assert packets_in(dumped) == [(45, 3, 25), (46, 3, 25)]
    assert packets_in(link.frames[3]) == [(48, 3, 25), (49, 3, 25)]


def test_a_dump_waits_while_the_transmitter_is_off_and_carries_on_at_tx_on(tmp_path):
    software, link = recorded_from(DUMP_FROM, 6, transmitter_on=False), FakeFrameLink()
    downlink = downlink_with(tmp_path, software, link)
    software.receive(DUMP, NOW)

    downlink.transmit(NOW + timedelta(seconds=1))
    software.receive(TX_ON, NOW + timedelta(seconds=1))
    downlink.transmit(NOW + timedelta(seconds=2))

    assert [channel_and_counts(frame)[0] for frame in link.frames] == [0, 1]
    first_dumped = link.frames[1][6 + 6 + 7 : 6 + 6 + 13]
    assert first_dumped == cuc_time(DUMP_FROM)
