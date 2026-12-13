"""Flight Dynamics in a Scenario run: never fetching, predicting from the run's element set."""

from datetime import timedelta

from fastapi.testclient import TestClient

from thrax.flight_dynamics.app import create_app
from thrax.flight_dynamics.tests.fakes import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    FakeSimClock,
    no_eclipses,
)
from thrax.flight_dynamics.tests.test_passes_api import passes_when_ready

LOADED = {
    "element_set": RECORDED_ELEMENT_SET,
    "fetched_at": "2026-10-28T08:00:00Z",
    "source": "operations/scenarios/element-sets/balkan-2.json",
}


def scenario_app(tmp_path, clock: FakeSimClock) -> TestClient:
    return TestClient(
        create_app(
            celestrak=None,
            store_folder=tmp_path,
            sim_clock=clock,
            eclipse_finder=no_eclipses,
            scenario=True,
        )
    )


def test_it_has_no_orbit_and_fetches_nothing_until_a_run_is_loaded(tmp_path):
    clock = FakeSimClock(RECORDED_EPOCH + timedelta(hours=1))
    with scenario_app(tmp_path, clock) as client:
        element_set = client.get("/element-set").json()

    assert element_set["kind"] == "no_orbit_data"
    assert element_set["last_attempt"] is None
    assert list(tmp_path.iterdir()) == []


def test_a_loaded_element_set_is_flown_and_predicted_on_the_scenario_clock(tmp_path):
    clock = FakeSimClock(RECORDED_EPOCH + timedelta(hours=1))
    with scenario_app(tmp_path, clock) as client:
        loaded = client.post("/instructor/element-set", json=LOADED)
        element_set = client.get("/element-set").json()
        passes = passes_when_ready(client)

    assert loaded.status_code == 204
    assert element_set["epoch"] == "2026-10-27T23:00:01.327680Z"
    assert element_set["fetched_at"] == "2026-10-28T08:00:00Z"
    assert passes["element_set_epoch"] == "2026-10-27T23:00:01.327680Z"
    assert passes["passes"]
    assert list(tmp_path.glob("*.json")) == []


def test_a_loaded_run_is_timed_by_its_simulator_at_once(tmp_path):
    """Between runs the Simulator is idle, so the last reading fell back to today's date."""
    clock = FakeSimClock(RECORDED_EPOCH + timedelta(hours=1))
    with scenario_app(tmp_path, clock) as client:
        client.post("/instructor/element-set", json=LOADED)

    assert clock.retries == 1


def test_the_live_flight_dynamics_has_no_instructor_endpoint(tmp_path):
    clock = FakeSimClock(RECORDED_EPOCH + timedelta(hours=1))
    app = create_app(celestrak=None, store_folder=tmp_path, sim_clock=clock)
    with TestClient(app) as client:
        answer = client.post("/instructor/element-set", json=LOADED)

    assert answer.status_code == 404
