"""Scenario Faults: injected and cleared by the Instructor, recorded with their actions."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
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
        listed = client.get("/scenario-runs/active/faults").json()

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
            "/scenario-runs/active/faults", json={"fault": {"kind": "wheel_seized"}}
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
        listed = client.get("/scenario-runs/active/faults").json()

    assert answer.status_code == 503
    assert listed == []
    assert actions(database_url, run_id) == []


def test_without_a_run_there_is_nothing_to_inject_into(database_url, services):
    with ops(database_url, services) as client:
        answer = client.post("/scenario-runs/active/faults", json=STUCK_OFF)
        listed = client.get("/scenario-runs/active/faults").json()

    assert (answer.status_code, listed) == (404, [])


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
