"""Records by mission: a Scenario run's Logbook, Procedure runs and Anomalies are its own."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.stations_client import InContact
from thrax.ops.tests.fakes import (
    FakeFlightDynamics,
    FakeScenarioServices,
    FakeStations,
    FakeYamcs,
    NoStations,
)

NOW = datetime(2026, 10, 31, 11, 0, tzinfo=UTC)
SCENARIO_AOS = datetime(2026, 10, 29, 23, 46, 11, tzinfo=UTC)


@pytest.fixture
def services() -> FakeScenarioServices:
    return FakeScenarioServices()


@pytest.fixture
def run_stations() -> FakeStations:
    return FakeStations()


def ops(database_url, services, run_stations) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(lambda: NOW),
            now=lambda: NOW,
            scenario_services=services,
            scenario_yamcs=FakeYamcs(lambda: SCENARIO_AOS),
            scenario_stations=run_stations,
            scenario_flight_dynamics=FakeFlightDynamics(),
            scenario_every_s=3600,
            run_checks_every_s=0.02,
        )
    )


def start_run(client: TestClient) -> str:
    run = client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()
    return str(run["id"])


def note(client: TestClient, text: str, mission: str = "live"):
    return client.post("/logbook/notes", params={"mission": mission}, json={"text": text})


def newest(client: TestClient, mission: str) -> list[str]:
    entries = client.get("/logbook", params={"limit": 50, "mission": mission}).json()
    return [entry["text"] for entry in entries]


def test_a_runs_notes_are_its_own_and_timed_on_the_scenario_clock(
    database_url, services, run_stations
):
    with ops(database_url, services, run_stations) as client:
        note(client, "Live: quiet night")
        mission = start_run(client)
        services.advance(timedelta(minutes=5))
        written = note(client, "Run: battery fine", mission).json()
        live = newest(client, "live")
        run = newest(client, mission)

    assert written["at"] == "2026-10-29T23:45:00Z"
    assert live == ["Live: quiet night"]
    assert run == ["Run: battery fine"]


def test_each_mission_has_its_own_active_procedure_run(database_url, services, run_stations):
    with ops(database_url, services, run_stations) as client:
        live = client.post("/procedures/pass-operations/runs")
        mission = start_run(client)
        run = client.post("/procedures/pass-operations/runs", params={"mission": mission})
        live_active = client.get("/runs/active").json()
        run_active = client.get("/runs/active", params={"mission": mission}).json()
        run_list = client.get("/runs", params={"mission": mission}).json()
        across = client.get(f"/runs/{live.json()['id']}", params={"mission": mission})

    assert (live.status_code, run.status_code) == (201, 201)
    assert live_active["id"] == live.json()["id"]
    assert run_active["id"] == run.json()["id"]
    assert [each["id"] for each in run_list] == [run.json()["id"]]
    assert across.status_code == 404


def test_a_runs_anomalies_are_its_own_and_numbered_on_from_the_live_missions(
    database_url, services, run_stations
):
    with ops(database_url, services, run_stations) as client:
        live = client.post("/anomalies", json={"title": "Live", "description": ""}).json()
        mission = start_run(client)
        run = client.post(
            "/anomalies", params={"mission": mission}, json={"title": "Run", "description": ""}
        ).json()
        live_list = client.get("/anomalies").json()
        run_list = client.get("/anomalies", params={"mission": mission}).json()
        across = client.get(f"/anomalies/{live['number']}", params={"mission": mission})

    assert run["number"] == live["number"] + 1
    assert [each["title"] for each in live_list] == ["Live"]
    assert [each["title"] for each in run_list] == ["Run"]
    assert across.status_code == 404


def test_a_write_to_a_run_that_has_ended_is_refused_but_its_records_still_read(
    database_url, services, run_stations
):
    with ops(database_url, services, run_stations) as client:
        mission = start_run(client)
        note(client, "Before the end", mission)
        client.post("/scenario-runs/active/end")
        refused = note(client, "After the end", mission)
        anomaly = client.post(
            "/anomalies", params={"mission": mission}, json={"title": "Late", "description": ""}
        )
        kept = newest(client, mission)
        unknown = note(client, "Never a run", "999")
        bad = client.get("/logbook", params={"limit": 5, "mission": "drop table"})

    assert (refused.status_code, refused.json()["detail"]) == (409, "The run has ended.")
    assert anomaly.status_code == 409
    assert kept == ["Before the end"]
    assert unknown.status_code == 409
    assert bad.status_code == 422


def test_the_handover_draft_reads_only_the_live_missions_notes(
    database_url, services, run_stations
):
    with ops(database_url, services, run_stations) as client:
        note(client, "Live note")
        mission = start_run(client)
        note(client, "Run note", mission)
        notes = client.get(
            "/logbook", params={"since": "2026-10-29T00:00:00Z", "kind": "note"}
        ).json()

    assert [entry["text"] for entry in notes] == ["Live note"]


def test_the_runs_watchers_write_its_entries_on_its_clock_and_stop_with_it(
    database_url, services, run_stations
):
    run_stations.contact = [
        InContact(station_id="dubbo", station_name="Dubbo", aos=SCENARIO_AOS, frames_received=0)
    ]
    with ops(database_url, services, run_stations) as client:
        mission = start_run(client)
        time.sleep(0.3)
        run = client.get("/logbook", params={"limit": 10, "mission": mission}).json()
        live = newest(client, "live")
        client.post("/scenario-runs/active/end")
        run_stations.contact = [
            InContact(station_id="plana", station_name="Plana", aos=SCENARIO_AOS, frames_received=0)
        ]
        time.sleep(0.2)
        after = newest(client, mission)

    assert [(entry["at"], entry["text"]) for entry in run] == [
        ("2026-10-29T23:46:11Z", "AOS · DUBBO")
    ]
    assert live == []
    assert after == ["AOS · DUBBO"]


def test_two_runs_of_one_scenario_each_get_their_own_entries(database_url, services, run_stations):
    run_stations.contact = [
        InContact(station_id="dubbo", station_name="Dubbo", aos=SCENARIO_AOS, frames_received=0)
    ]
    with ops(database_url, services, run_stations) as client:
        first = start_run(client)
        time.sleep(0.2)
        client.post("/scenario-runs/active/end")
        second = start_run(client)
        time.sleep(0.2)
        entries = [newest(client, first), newest(client, second)]

    assert entries == [["AOS · DUBBO"], ["AOS · DUBBO"]]
