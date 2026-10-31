"""Scenario Faults: injected and cleared by the Instructor, recorded with their actions."""

import random
import shutil
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import SCENARIOS_DIRECTORY, create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeScenarioServices, FakeYamcs, NoStations

NOW = datetime(2026, 10, 31, 11, 0, tzinfo=UTC)
STUCK_OFF = {"fault": {"kind": "heater_stuck", "state": "OFF"}}


@pytest.fixture
def services() -> FakeScenarioServices:
    return FakeScenarioServices()


def ops(database_url: str, services: FakeScenarioServices) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(lambda: NOW),
            scenario_services=services,
            scenario_every_s=3600,
        )
    )


def start(client: TestClient) -> int:
    return client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()["id"]


def actions(database_url: str, run_id: int) -> list[tuple[str, str]]:
    with psycopg.connect(database_url) as connection:
        rows = connection.execute(
            "SELECT action, scenario_at FROM scenario_action WHERE run_id = %s ORDER BY id",
            (run_id,),
        ).fetchall()
    return [(kind, at.isoformat()) for kind, at in rows]


def test_an_injected_fault_acts_now_is_known_and_is_recorded(database_url, services):
    with ops(database_url, services) as client:
        run_id = start(client)
        services.advance(timedelta(minutes=30))
        injected = client.post("/scenario-runs/active/faults", json=STUCK_OFF)
        listed = client.get("/scenario-runs/active/faults").json()["faults"]

    assert injected.status_code == 201
    fault = injected.json()
    assert fault["fault"] == {"kind": "heater_stuck", "state": "OFF"}
    assert (fault["source"], fault["known_in_advance"], fault["cleared_at"]) == (
        "injected",
        True,
        None,
    )
    assert fault["onset_at"] == "2026-10-30T00:10:00Z"
    assert listed == [fault]
    assert services.calls[-1] == ("inject_fault", fault["id"], "heater_stuck")
    assert actions(database_url, run_id) == [("inject", "2026-10-30T00:10:00+00:00")]


def test_settings_take_their_defaults_and_out_of_range_ones_are_refused(database_url, services):
    with ops(database_url, services) as client:
        start(client)
        degraded = client.post(
            "/scenario-runs/active/faults", json={"fault": {"kind": "battery_cell_degraded"}}
        ).json()
        too_much = client.post(
            "/scenario-runs/active/faults",
            json={"fault": {"kind": "array_string_lost", "output_lost": 1.5}},
        )
        unknown = client.post(
            "/scenario-runs/active/faults", json={"fault": {"kind": "wheel_melted"}}
        )

    assert degraded["fault"] == {"kind": "battery_cell_degraded", "capacity_lost": 0.25}
    assert (too_much.status_code, unknown.status_code) == (422, 422)


def test_clear_ends_an_injected_fault_once_and_is_recorded(database_url, services):
    with ops(database_url, services) as client:
        run_id = start(client)
        fault_id = client.post("/scenario-runs/active/faults", json=STUCK_OFF).json()["id"]
        services.advance(timedelta(minutes=5))
        cleared = client.post(f"/scenario-runs/active/faults/{fault_id}/clear")
        again = client.post(f"/scenario-runs/active/faults/{fault_id}/clear")
        missing = client.post("/scenario-runs/active/faults/999/clear")

    assert cleared.json()["cleared_at"] == "2026-10-29T23:45:00Z"
    assert (again.status_code, missing.status_code) == (409, 409)
    assert [kind for kind, _ in actions(database_url, run_id)] == ["inject", "clear"]


def test_nothing_is_recorded_when_the_simulator_doesnt_take_the_fault(database_url, services):
    with ops(database_url, services) as client:
        run_id = start(client)
        services.down = True
        answer = client.post("/scenario-runs/active/faults", json=STUCK_OFF)
        services.down = False
        listed = client.get("/scenario-runs/active/faults").json()["faults"]

    assert answer.status_code == 503
    assert listed == []
    assert actions(database_url, run_id) == []


def test_without_a_run_there_is_nothing_to_inject_into(database_url, services):
    with ops(database_url, services) as client:
        answer = client.post("/scenario-runs/active/faults", json=STUCK_OFF)
        listed = client.get("/scenario-runs/active/faults").json()

    assert (answer.status_code, listed) == (404, {"revealed": False, "faults": []})


def test_the_database_keeps_a_fault_as_recorded(database_url, services):
    with ops(database_url, services) as client:
        start(client)
        client.post("/scenario-runs/active/faults", json=STUCK_OFF)
        client.post("/scenario-runs/active/end")

    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never deleted"),
    ):
        connection.execute("DELETE FROM scenario_fault")
    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never changed"),
    ):
        connection.execute("UPDATE scenario_fault SET cleared_at = now()")
    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never changed"),
    ):
        connection.execute("UPDATE scenario_fault SET onset_at = now()")


COLD = """\
id: cold
title: Cold
version: 1
purpose: A heater that sticks, and one Fault of two.
start:
  epoch: 2026-10-29T23:40:00Z
  element_set: balkan-2-2026-10-29.json
  state_of_charge_pct: 70
  mode: NOMINAL
  adcs_mode: NADIR
  heater: AUTO
length_hours: 12
faults:
  - kind: heater_stuck
    state: "OFF"
    window: [1, 6]
    recovered_when: { parameter: BAT_T, min: 0 }
  - one_of:
      - { kind: battery_cell_degraded, recovered_when: { parameter: BAT_SOC, min: 40 } }
      - { kind: array_string_lost, recovered_when: { parameter: BAT_SOC, min: 40 } }
    window: [2, 8]
"""
EPOCH = datetime(2026, 10, 29, 23, 40, tzinfo=UTC)


@pytest.fixture
def cold_directory(tmp_path):
    (tmp_path / "element-sets").mkdir()
    shutil.copy(
        SCENARIOS_DIRECTORY / "element-sets" / "balkan-2-2026-10-29.json", tmp_path / "element-sets"
    )
    (tmp_path / "cold.yaml").write_text(COLD)
    return tmp_path


def cold_ops(database_url, services, directory, seed: int) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(lambda: NOW),
            scenario_services=services,
            scenario_every_s=3600,
            scenarios_directory=directory,
            draws=random.Random(seed),
        )
    )


def test_the_draws_fall_in_their_windows_and_go_to_the_simulator_alone(
    database_url, services, cold_directory
):
    with cold_ops(database_url, services, cold_directory, seed=7) as client:
        listed = client.get("/scenarios").json()
        run = client.post("/scenario-runs", json={"scenario_id": "cold"}).json()
        faults = client.get("/scenario-runs/active/faults").json()["faults"]
        active = client.get("/scenario-runs/active").json()

    assert listed[0]["faults"] == [
        "heater stuck OFF, at a random time in hours 1 to 6",
        "one Fault of 2, at a random time in hours 2 to 8",
    ]
    stuck, chosen = services.scheduled
    assert stuck["fault"] == {"kind": "heater_stuck", "state": "OFF"}
    assert chosen["fault"]["kind"] in ("battery_cell_degraded", "array_string_lost")
    for scheduled, (low, high) in zip(services.scheduled, [(1, 6), (2, 8)], strict=True):
        onset = datetime.fromisoformat(scheduled["onset"])
        assert EPOCH + timedelta(hours=low) <= onset <= EPOCH + timedelta(hours=high)
        assert onset.microsecond == 0
    # The draws stay out of every answer the browser reads.
    assert faults == []
    assert "heater_stuck" not in str(run) + str(active) + str(listed)
    with psycopg.connect(database_url) as connection:
        stored = connection.execute(
            "SELECT source, known_in_advance, recovered_when::text FROM scenario_fault ORDER BY id"
        ).fetchall()
    assert [(source, known) for source, known, _ in stored] == [
        ("drawn", False),
        ("drawn", False),
    ]
    assert '"parameter": "BAT_T"' in stored[0][2]


def test_one_seed_draws_the_same_faults_and_onsets(database_url, cold_directory):
    drawn = []
    for _ in range(2):
        services = FakeScenarioServices()
        with cold_ops(database_url, services, cold_directory, seed=11) as client:
            client.post("/scenario-runs", json={"scenario_id": "cold"})
            client.post("/scenario-runs/active/end")
        drawn.append(services.scheduled)

    first, second = ([(each["fault"], each["onset"]) for each in run] for run in drawn)
    assert first == second


def test_nothing_starts_when_the_simulator_doesnt_take_the_schedule(database_url, cold_directory):
    services = FakeScenarioServices()
    with cold_ops(database_url, services, cold_directory, seed=3) as client:
        services.fail_on = "schedule_faults"
        answer = client.post("/scenario-runs", json={"scenario_id": "cold"})
        active = client.get("/scenario-runs/active").json()

    assert answer.status_code == 503
    assert active is None


def test_reveal_shows_the_draws_once_and_marks_them_known(database_url, services, cold_directory):
    with cold_ops(database_url, services, cold_directory, seed=7) as client:
        run_id = client.post("/scenario-runs", json={"scenario_id": "cold"}).json()["id"]
        services.advance(timedelta(hours=2))
        client.post(
            "/scenario-runs/active/faults", json={"fault": {"kind": "heater_stuck", "state": "ON"}}
        )
        hidden = client.get("/scenario-runs/active/faults").json()
        revealed = client.post("/scenario-runs/active/reveal").json()
        listed = client.get("/scenario-runs/active/faults").json()
        again = client.post("/scenario-runs/active/reveal")

    assert hidden["revealed"] is False
    assert [each["source"] for each in hidden["faults"]] == ["injected"]
    assert revealed == listed
    assert sorted(each["source"] for each in listed["faults"]) == ["drawn", "drawn", "injected"]
    assert all(each["known_in_advance"] for each in listed["faults"])
    assert again.status_code == 409
    assert actions(database_url, run_id)[-1] == ("reveal", "2026-10-30T01:40:00+00:00")


def test_an_ended_run_carries_its_faults_and_unrevealed_ones_stay_unknown(
    database_url, services, cold_directory
):
    with cold_ops(database_url, services, cold_directory, seed=7) as client:
        client.post("/scenario-runs", json={"scenario_id": "cold"})
        ended = client.post("/scenario-runs/active/end").json()
        newest = client.get("/scenario-runs/newest").json()

    assert ended["faults"][0]["fault"]["kind"] == "heater_stuck"
    assert [each["known_in_advance"] for each in ended["faults"]] == [False, False]
    assert newest == ended


def test_a_station_outage_needs_a_station_from_the_catalogue(database_url, services):
    with ops(database_url, services) as client:
        start(client)
        outage = client.post(
            "/scenario-runs/active/faults",
            json={"fault": {"kind": "station_outage", "station": "dubbo"}},
        )
        nowhere = client.post(
            "/scenario-runs/active/faults",
            json={"fault": {"kind": "station_outage", "station": "nowhere"}},
        )

    assert outage.json()["fault"] == {"kind": "station_outage", "station": "dubbo", "hours": 6.0}
    assert nowhere.status_code == 422
