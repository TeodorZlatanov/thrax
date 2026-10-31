"""Debriefs: every run listed on S14, and an ended run's Faults with the truth of their onsets."""

import random
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeScenarioServices, FakeYamcs, NoStations
from thrax.ops.tests.test_scenario_faults import cold_ops
from thrax.ops.yamcs_client import AlarmRecord, ValueRange


@pytest.fixture
def services() -> FakeScenarioServices:
    return FakeScenarioServices()


def run_cold(client: TestClient, services: FakeScenarioServices, hours: float) -> int:
    run_id = client.post("/scenario-runs", json={"scenario_id": "cold"}).json()["id"]
    services.advance(timedelta(hours=hours))
    client.post("/scenario-runs/active/end")
    return run_id


def test_s14_lists_every_run_newest_first_and_by_scenario(database_url, services, cold_directory):
    with cold_ops(database_url, services, cold_directory, seed=7) as client:
        first = run_cold(client, services, 1)
        second = run_cold(client, services, 2)
        listed = client.get("/debriefs").json()
        filtered = client.get("/debriefs", params={"scenario": "quiet-day"}).json()

    assert [run["id"] for run in listed] == [second, first]
    assert listed[0]["title"] == "Cold"
    assert (listed[0]["ended_by"], listed[0]["signed"]) == ("instructor", False)
    assert listed[0]["clock_end"] == "2026-10-30T01:40:00Z"
    assert filtered == []


def test_a_debrief_shows_every_fault_and_which_came_before_the_end(
    database_url, services, cold_directory
):
    with cold_ops(database_url, services, cold_directory, seed=7) as client:
        run_id = run_cold(client, services, 12)
        early = run_cold(client, services, 0.5)
        debrief = client.get(f"/debriefs/{run_id}").json()
        short = client.get(f"/debriefs/{early}").json()

    assert debrief["run"]["id"] == run_id
    assert [fault["came"] for fault in debrief["faults"]] == [True, True]
    assert debrief["faults"][0]["fault"] == {"kind": "heater_stuck", "state": "OFF"}
    assert debrief["faults"][0]["known_in_advance"] is False
    assert [fault["came"] for fault in short["faults"]] == [False, False]


def test_a_run_still_going_keeps_its_truth(database_url, services, cold_directory):
    with cold_ops(database_url, services, cold_directory, seed=7) as client:
        run_id = client.post("/scenario-runs", json={"scenario_id": "cold"}).json()["id"]
        going = client.get(f"/debriefs/{run_id}")
        missing = client.get("/debriefs/999")

    assert going.status_code == 409
    assert missing.status_code == 404


def test_the_end_measures_each_faults_times_from_the_runs_records(
    database_url, services, cold_directory
):
    run_yamcs = FakeYamcs()
    with TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(),
            scenario_services=services,
            scenario_yamcs=run_yamcs,
            scenario_every_s=3600,
            scenarios_directory=cold_directory,
            draws=random.Random(7),
        )
    ) as client:
        run_id = client.post("/scenario-runs", json={"scenario_id": "cold"}).json()["id"]
        onset = datetime.fromisoformat(services.scheduled[0]["onset"])
        run_yamcs.alarms = [
            AlarmRecord(
                name="/BALKAN2/BAT_T",
                seq_num=1,
                level="WARN",
                triggered_at=onset + timedelta(minutes=10),
                label="BAT_T",
                value="-0.4",
                dumped=False,
                acknowledged_at=onset + timedelta(minutes=20),
                comment=None,
            )
        ]
        run_yamcs.ranges = {
            "BAT_T": [ValueRange(start=onset + timedelta(hours=2), value="0.5", samples=3)],
            "BAT_SOC": [],
        }
        services.advance(onset + timedelta(minutes=35) - services.clock_now.utc)
        client.post(
            "/anomalies",
            params={"mission": str(run_id)},
            json={"title": "Battery cold", "description": ""},
        )
        services.advance(timedelta(hours=12))
        client.post("/scenario-runs/active/end")
        debrief = client.get(f"/debriefs/{run_id}").json()

    stuck = debrief["faults"][0]
    assert stuck["fault"]["kind"] == "heater_stuck"
    assert (stuck["detect_after_s"], stuck["diagnose_after_s"], stuck["recover_after_s"]) == (
        20 * 60,
        None,
        2 * 3600,
    )
    assert stuck["measured_at"] is not None


def test_the_timeline_puts_the_truth_beside_the_operator_by_scenario_time(
    database_url, services, cold_directory
):
    with cold_ops(database_url, services, cold_directory, seed=7) as client:
        run_id = client.post("/scenario-runs", json={"scenario_id": "cold"}).json()["id"]
        mission = {"mission": str(run_id)}
        services.advance(timedelta(minutes=10))
        client.post(
            "/scenario-runs/active/faults", json={"fault": {"kind": "heater_stuck", "state": "ON"}}
        )
        services.advance(timedelta(minutes=5))
        client.post("/logbook/notes", params=mission, json={"text": "Battery warm, oddly"})
        services.advance(timedelta(minutes=5))
        anomaly = client.post(
            "/anomalies", params=mission, json={"title": "Battery warm", "description": ""}
        ).json()
        services.advance(timedelta(minutes=1))
        client.post("/scenario-runs/active/reveal")
        services.advance(timedelta(hours=12))
        client.post("/scenario-runs/active/end")
        rows = client.get(f"/debriefs/{run_id}").json()["timeline"]

    assert [(row["side"], row["text"]) for row in rows[:5]] == [
        ("truth", "Fault: heater stuck ON"),
        ("truth", "Injected: heater stuck ON"),
        ("operator", "Battery warm, oddly"),
        ("operator", f"AN-{anomaly['number']:04d} opened · Battery warm"),
        ("truth", "Revealed the drawn Faults"),
    ]
    assert rows[3]["opens"] == {"kind": "anomaly", "id": str(anomaly["number"])}
    assert rows[2]["opens"]["kind"] == "entry"
    assert [row["at"] for row in rows] == sorted(row["at"] for row in rows)
    assert rows[-1]["text"] == "Run ended"
