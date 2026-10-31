"""The Scenario Simulator: idle until `ops` loads a run, then flying it on the run's own clock."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.sim.app import create_app
from thrax.sim.scenario_app import create_scenario_app
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET, RECORDED_EPOCH
from thrax.sim.tests.test_downlink import FakeFrameLink, housekeeping_of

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
