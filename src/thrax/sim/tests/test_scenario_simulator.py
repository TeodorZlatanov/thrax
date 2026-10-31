"""The Scenario Simulator: idle until `ops` loads a run, then flying it on the run's own clock."""

import socket
import struct
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.sim.app import create_app
from thrax.sim.scenario_app import create_scenario_app
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET, RECORDED_EPOCH
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME
from thrax.sim.tests.test_downlink import FakeFrameLink, housekeeping_of, packets_in

EPOCH = RECORDED_EPOCH.replace(microsecond=0) + timedelta(hours=1)
START = {
    "epoch": EPOCH.isoformat(),
    "element_set": RECORDED_ELEMENT_SET,
    "state_of_charge_pct": 64.5,
    "mode": "SAFE",
    "adcs_mode": "SUN",
    "heater": "OFF",
}


def scenario(link: FakeFrameLink) -> TestClient:
    return TestClient(
        create_scenario_app(
            now=lambda: datetime.now(UTC),
            frame_link=link,
            transmit_every=timedelta(seconds=1),
        )
    )


def frames_once(link: FakeFrameLink, count: int, wait_s: float = 3) -> list[bytes]:
    deadline = time.monotonic() + wait_s
    while len(link.frames) < count and time.monotonic() < deadline:
        time.sleep(0.01)
    return list(link.frames)


def scenario_time(client: TestClient) -> datetime:
    return datetime.fromisoformat(client.get("/clock").json()["utc"])


def test_it_is_idle_and_silent_until_a_run_is_loaded():
    link = FakeFrameLink()
    with scenario(link) as client:
        clock = client.get("/clock").json()
        position = client.get("/position").json()
        time.sleep(0.3)

    assert clock == {"mode": "idle"}
    assert position["kind"] == "no_orbit_data"
    assert link.frames == []


def test_a_loaded_run_flies_from_its_start_state_at_1x():
    link = FakeFrameLink()
    with scenario(link) as client:
        loaded = client.post("/instructor/load", json=START)
        [first] = frames_once(link, 1)[:1]
        clock = client.get("/clock").json()
        position = client.get("/position").json()

    assert loaded.status_code == 204
    _, _, values = housekeeping_of(first)
    # The structure ID comes first, then State of charge in hundredths of a percent; Mode is 8th.
    assert (values[1], values[7]) == (6450, 2)
    assert clock["mode"] == "scenario"
    assert (clock["speed"], clock["speed_in_force"], clock["paused"]) == (1, 1, False)
    assert EPOCH <= datetime.fromisoformat(clock["utc"]) < EPOCH + timedelta(seconds=5)
    assert position["kind"] == "position"


def test_the_instructor_sets_the_speed_and_pauses():
    link = FakeFrameLink()
    with scenario(link) as client:
        client.post("/instructor/load", json=START)
        client.put("/instructor/clock", json={"speed": 60, "paused": False})
        before = scenario_time(client)
        frames_once(link, 30)
        fast = scenario_time(client) - before
        client.put("/instructor/clock", json={"speed": 60, "paused": True})
        paused_at = scenario_time(client)
        time.sleep(0.3)
        held = scenario_time(client)
        refused = client.put("/instructor/clock", json={"speed": 5, "paused": False})

    assert len(link.frames) >= 30
    assert fast >= timedelta(seconds=25)
    assert held == paused_at
    assert refused.status_code == 422


def test_a_pass_window_holds_the_clock_at_1x():
    link = FakeFrameLink()
    with scenario(link) as client:
        client.post("/instructor/load", json=START)
        now = scenario_time(client)
        client.put(
            "/instructor/windows",
            json=[{"aos": now.isoformat(), "los": (now + timedelta(hours=1)).isoformat()}],
        )
        client.put("/instructor/clock", json={"speed": 60, "paused": False})
        clock = client.get("/clock").json()

    assert (clock["speed"], clock["speed_in_force"], clock["held"]) == (60, 1, True)


def test_ending_the_run_makes_it_idle_and_silent_again():
    link = FakeFrameLink()
    with scenario(link) as client:
        client.post("/instructor/load", json=START)
        frames_once(link, 1)
        ended = client.post("/instructor/end")
        sent = len(link.frames)
        time.sleep(1.2)
        clock = client.get("/clock").json()
        changed = client.put("/instructor/clock", json={"speed": 10, "paused": False})

    assert ended.status_code == 204
    assert len(link.frames) == sent
    assert clock == {"mode": "idle"}
    assert changed.status_code == 409


@pytest.mark.parametrize(
    "change",
    [{"mode": "SLEEP"}, {"state_of_charge_pct": 101}, {"epoch": "2026-10-29T23:40:00"}],
)
def test_a_start_state_the_spacecraft_cant_have_is_refused(change):
    with scenario(FakeFrameLink()) as client:
        answer = client.post("/instructor/load", json={**START, **change})
        clock = client.get("/clock").json()

    assert answer.status_code == 422
    assert clock == {"mode": "idle"}


def test_the_live_simulator_has_no_instructor_channel(tmp_path):
    app = create_app(
        state_folder=tmp_path, orbit_data_folder=tmp_path, now=lambda: datetime.now(UTC)
    )
    with TestClient(app) as client:
        answers = [
            client.post("/instructor/load", json=START).status_code,
            client.put("/instructor/clock", json={"speed": 60, "paused": False}).status_code,
            client.post("/instructor/end").status_code,
        ]

    assert answers == [404, 404, 404]


def test_an_injected_fault_acts_from_the_next_tick_and_a_clear_ends_it():
    link = FakeFrameLink()
    with scenario(link) as client:
        client.post("/instructor/load", json=START)
        frames_once(link, 1)
        injected = client.post(
            "/instructor/faults", json={"id": 7, "fault": {"kind": "heater_stuck", "state": "ON"}}
        )
        listed = client.get("/instructor/faults").json()
        cleared = client.delete("/instructor/faults/7")
        missing = client.delete("/instructor/faults/8")

    assert injected.status_code == 201
    assert [each["id"] for each in listed] == [7]
    assert listed[0]["fault"] == {"kind": "heater_stuck", "state": "ON"}
    assert cleared.json()["cleared_at"] is not None
    assert missing.status_code == 404


HOUSEKEEPING = struct.Struct(">BHHhHHHBIBhIBIBBH" + "BhhhhhhhhhhHH" + "HHHH")


def heater_load_and_time(frame: bytes) -> tuple[float, int]:
    """HEATER_P in watts, and the packet's onboard seconds, from a Frame's Housekeeping."""
    values = HOUSEKEEPING.unpack(frame[25 : 25 + HOUSEKEEPING.size])
    seconds = struct.unpack(">I", frame[19:23])[0]
    return values[33] / 100, seconds


def test_a_scheduled_fault_comes_in_at_its_onset_at_60x():
    link = FakeFrameLink()
    with scenario(link) as client:
        client.post("/instructor/load", json={**START, "mode": "NOMINAL", "heater": "OFF"})
        onset = EPOCH + timedelta(minutes=2)
        client.put(
            "/instructor/faults",
            json=[
                {
                    "id": 1,
                    "fault": {"kind": "heater_stuck", "state": "ON"},
                    "onset": onset.isoformat(),
                }
            ],
        )
        client.put("/instructor/clock", json={"speed": 60, "paused": False})
        frames_once(link, 200, wait_s=6)

    loads = [heater_load_and_time(frame)[0] for frame in link.frames]
    first_on = loads.index(1.0)
    # One Frame a Scenario second from the epoch: the heater draws from the 120th second on.
    assert first_on in (119, 120)
    assert set(loads[:first_on]) == {0.0}
    assert set(loads[first_on:]) == {1.0}


def test_a_load_clears_the_last_runs_faults():
    with scenario(FakeFrameLink()) as client:
        client.post("/instructor/load", json=START)
        client.post(
            "/instructor/faults", json={"id": 1, "fault": {"kind": "heater_stuck", "state": "OFF"}}
        )
        client.post("/instructor/load", json=START)
        listed = client.get("/instructor/faults").json()

    assert listed == []


def test_a_fault_with_a_setting_out_of_range_is_refused():
    with scenario(FakeFrameLink()) as client:
        client.post("/instructor/load", json=START)
        answer = client.post(
            "/instructor/faults",
            json={"id": 1, "fault": {"kind": "array_string_lost", "output_lost": 1.5}},
        )

    assert answer.status_code == 422


def test_a_failed_transmitter_sends_nothing_from_its_next_tick():
    link = FakeFrameLink()
    with scenario(link) as client:
        client.post("/instructor/load", json=START)
        frames_once(link, 1)
        client.post("/instructor/faults", json={"id": 1, "fault": {"kind": "transmitter_failed"}})
        time.sleep(1.2)
        sent = len(link.frames)
        time.sleep(2.1)
        silent = len(link.frames) - sent
        client.delete("/instructor/faults/1")
        frames_once(link, sent + 1)

    assert silent == 0
    assert len(link.frames) > sent


def pinged(link: FakeFrameLink) -> bool:
    return any(packet[1:] == (17, 2) for frame in link.frames for packet in packets_in(frame))


def test_a_failed_receiver_hears_no_command_until_it_is_cleared():
    link = FakeFrameLink()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = create_scenario_app(
        now=lambda: datetime.now(UTC),
        frame_link=link,
        commands_port=port,
        transmit_every=timedelta(seconds=1),
    )
    with TestClient(app) as client:
        client.post("/instructor/load", json=START)
        client.post("/instructor/faults", json={"id": 1, "fault": {"kind": "receiver_failed"}})
        frames_once(link, 2)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ground_station:
            ground_station.sendto(RECORDED_PING_FRAME, ("127.0.0.1", port))
        time.sleep(2.2)
        deaf = pinged(link)
        client.delete("/instructor/faults/1")
        time.sleep(1.2)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ground_station:
            ground_station.sendto(RECORDED_PING_FRAME, ("127.0.0.1", port))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and not pinged(link):
            time.sleep(0.05)

    assert not deaf
    assert pinged(link)
