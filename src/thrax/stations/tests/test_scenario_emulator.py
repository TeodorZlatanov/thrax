"""The Ground Station Emulator in a Scenario run: on the run's clock, and reset at each start."""

import random
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from thrax.stations.app import create_app
from thrax.stations.pass_log import PassLog
from thrax.stations.scenario_time import ScenarioTime
from thrax.stations.simulator_position import PositionReading
from thrax.stations.tests.test_emulator import (
    NOW,
    PLANA,
    STATIONS,
    TRANSMITTER,
    UPLINK_RADIO,
    FakeYamcs,
    overhead,
)

REAL = datetime(2026, 10, 31, 12, 0, tzinfo=UTC)


class RealTime:
    def __init__(self) -> None:
        self.at = REAL

    def __call__(self) -> datetime:
        return self.at


def scenario_emulator(tmp_path, *, scenario: bool) -> TestClient:
    return TestClient(
        create_app(
            stations=STATIONS,
            transmitter=TRANSMITTER,
            draws=random.Random(0),
            read_position=lambda: PositionReading(utc=NOW, teme=overhead(PLANA, NOW)),
            yamcs_link=FakeYamcs(),
            frames_port=None,
            uplink_radio=UPLINK_RADIO,
            simulator_link=FakeYamcs(),
            commands_port=None,
            pass_log=PassLog(tmp_path),
            now=lambda: NOW,
            position_every_s=0.01,
            scenario=scenario,
        )
    )


def test_a_reset_forgets_the_links_and_empties_the_pass_log(tmp_path):
    (tmp_path / "pass-log.jsonl").write_text("{}\n")
    with scenario_emulator(tmp_path, scenario=True) as client:
        before = client.get("/contact").json()
        reset = client.post("/instructor/reset")
        after = client.get("/contact").json()

    assert reset.status_code == 204
    assert before["prime"] == "plana"
    assert after["last_passes"] == []
    assert not (tmp_path / "pass-log.jsonl").exists()


def test_the_live_emulator_has_no_reset(tmp_path):
    with scenario_emulator(tmp_path, scenario=False) as client:
        answer = client.post("/instructor/reset")

    assert answer.status_code == 404


class Answer:
    """One answer from the Scenario Simulator's clock."""

    def __init__(self, body: dict) -> None:
        self._body = body

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self._body


def test_the_scenario_time_runs_on_from_its_last_reading_at_the_speed_in_force(monkeypatch):
    real = RealTime()
    time = ScenarioTime("http://scenario-sim:8001/clock", real_now=real)
    scenario = datetime(2026, 10, 29, 23, 40, tzinfo=UTC)
    body = {"mode": "scenario", "utc": scenario.isoformat(), "speed_in_force": 60}
    monkeypatch.setattr("httpx2.get", lambda *args, **kwargs: Answer(body))
    time.refresh()
    real.at += timedelta(seconds=2)

    assert time.now() == scenario + timedelta(minutes=2)


def test_between_runs_the_time_is_real_utc(monkeypatch):
    real = RealTime()
    time = ScenarioTime("http://scenario-sim:8001/clock", real_now=real)
    monkeypatch.setattr("httpx2.get", lambda *args, **kwargs: Answer({"mode": "idle"}))
    time.refresh()

    assert time.now() == REAL
