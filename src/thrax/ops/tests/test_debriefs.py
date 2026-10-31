"""Debriefs: every run listed on S14, and an ended run's Faults with the truth of their onsets."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.tests.fakes import FakeScenarioServices
from thrax.ops.tests.test_scenario_faults import cold_ops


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
