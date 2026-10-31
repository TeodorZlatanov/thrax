"""Scenario runs: one at a time, started on the Scenario services, ended by plan or by hand."""

import time
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.flight_dynamics_client import ElementSetInUse
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeScenarioServices, FakeYamcs, NoStations
from thrax.ops.yamcs_client import ReceivedValue

NOW = datetime(2026, 10, 31, 11, 0, tzinfo=UTC)
EPOCH = "2026-10-29T23:40:00+00:00"


def ops(database_url: str, services: FakeScenarioServices) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(lambda: NOW),
            scenario_services=services,
            # The tests look at the clock themselves, through the watch below.
            scenario_every_s=3600,
        )
    )


@pytest.fixture
def services() -> FakeScenarioServices:
    return FakeScenarioServices()


def start(client: TestClient):
    return client.post("/scenario-runs", json={"scenario_id": "quiet-day"})


def test_a_run_clears_the_archive_loads_the_start_and_sets_yamcs_time(database_url, services):
    with ops(database_url, services) as client:
        started = start(client)
        active = client.get("/scenario-runs/active").json()

    assert started.status_code == 201
    run = started.json()
    assert active == run
    assert (run["scenario_id"], run["scenario_version"], run["started_from"]) == (
        "quiet-day",
        1,
        "file",
    )
    assert run["scenario"]["title"] == "Quiet day"
    assert run["clock_start"] == "2026-10-29T23:40:00Z"
    assert run["ended_at"] is None
    assert services.calls == [
        ("clear_archive",),
        ("load", EPOCH, "NOMINAL"),
        ("schedule_faults", []),
        ("set_yamcs_time", EPOCH, 1),
    ]


def test_a_second_start_is_refused_naming_the_run_in_progress(database_url, services):
    with ops(database_url, services) as client:
        start(client)
        second = start(client)

    assert second.status_code == 409
    assert second.json()["detail"] == "Quiet day is running. End the run in progress first."
    assert [call[0] for call in services.calls].count("load") == 1


def test_nothing_starts_when_the_scenario_services_are_down(database_url, services):
    services.down = True
    with ops(database_url, services) as client:
        started = start(client)
        active = client.get("/scenario-runs/active").json()

    assert started.status_code == 503
    assert started.json()["detail"] == (
        "The Scenario services aren't responding. Start them with ./manage.py up."
    )
    assert active is None


def test_an_unknown_scenario_is_not_found(database_url, services):
    with ops(database_url, services) as client:
        answer = client.post("/scenario-runs", json={"scenario_id": "no-such-scenario"})

    assert answer.status_code == 404


def test_end_run_idles_the_simulator_and_records_the_end(database_url, services):
    with ops(database_url, services) as client:
        start(client)
        services.advance(timedelta(hours=2))
        ended = client.post("/scenario-runs/active/end").json()
        active = client.get("/scenario-runs/active").json()
        newest = client.get("/scenario-runs/newest").json()
        listed = client.get("/scenarios").json()
        again = client.post("/scenario-runs/active/end")

    assert ended["ended_by"] == "instructor"
    assert ended["clock_end"] == "2026-10-30T01:40:00Z"
    assert ended["ended_at"] is not None
    assert services.calls[-1] == ("end",)
    assert active is None
    assert newest == ended
    assert {scenario["id"]: scenario["last_run_ended_at"] for scenario in listed}["quiet-day"] == (
        ended["ended_at"]
    )
    assert again.status_code == 404


def test_a_run_ends_by_plan_once_its_length_has_passed_on_the_scenario_clock(
    database_url, services
):
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=FakeYamcs(lambda: NOW),
        scenario_services=services,
        scenario_every_s=0.05,
    )
    with TestClient(app) as client:
        start(client)
        services.advance(timedelta(hours=23, minutes=59))
        still = client.get("/scenario-runs/active").json()
        services.advance(timedelta(minutes=2))
        ended = None
        for _ in range(100):
            ended = client.get("/scenario-runs/newest").json()
            if ended["ended_at"]:
                break
            client.get("/health")

    assert still is not None
    assert ended is not None
    assert ended["ended_by"] == "plan"
    assert ended["clock_end"] == "2026-10-30T23:41:00Z"


def test_a_simulator_found_idle_mid_run_ends_it_as_restarted(database_url, services):
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=FakeYamcs(lambda: NOW),
        scenario_services=services,
        scenario_every_s=0.05,
    )
    with TestClient(app) as client:
        start(client)
        services.clock_now = None
        ended = None
        for _ in range(100):
            ended = client.get("/scenario-runs/newest").json()
            if ended["ended_at"]:
                break

    assert ended is not None
    assert ended["ended_by"] == "restart"


def test_a_run_still_active_carries_on_when_ops_restarts(database_url, services):
    with ops(database_url, services) as client:
        run = start(client).json()
    with ops(database_url, services) as client:
        active = client.get("/scenario-runs/active").json()

    assert active == run


def test_the_database_refuses_to_change_a_finished_run_or_add_a_second_active(
    database_url, services
):
    with ops(database_url, services) as client:
        start(client)
        client.post("/scenario-runs/active/end")

    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never changed"),
    ):
        connection.execute("UPDATE scenario_run SET scenario_version = 2")
    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never changed or deleted"),
    ):
        connection.execute("DELETE FROM scenario_action")
    insert = (
        "INSERT INTO scenario_run (scenario_id, scenario_version, scenario, "
        "started_from, started_at, clock_start) "
        "VALUES ('quiet-day', 1, '{}', 'file', now(), now())"
    )
    with psycopg.connect(database_url) as connection:
        connection.execute(insert)
        with pytest.raises(psycopg.errors.UniqueViolation):
            connection.execute(insert)


def test_a_clock_change_reaches_the_simulator_and_yamcs_and_is_recorded(database_url, services):
    with ops(database_url, services) as client:
        start(client)
        services.advance(timedelta(minutes=10))
        changed = client.put("/scenario-runs/active/clock", json={"speed": 60, "paused": False})
        paused = client.put("/scenario-runs/active/clock", json={"speed": 60, "paused": True})
        refused = client.put("/scenario-runs/active/clock", json={"speed": 5, "paused": False})
        run_id = changed.json()["id"]

    assert (changed.status_code, paused.status_code, refused.status_code) == (200, 200, 422)
    assert services.calls[-4:] == [
        ("set_clock", 60, False),
        ("set_yamcs_time", "2026-10-29T23:50:00+00:00", 60),
        ("set_clock", 60, True),
        ("set_yamcs_time", "2026-10-29T23:50:00+00:00", 0),
    ]
    with psycopg.connect(database_url) as connection:
        actions = connection.execute(
            "SELECT action, scenario_at, detail::text FROM scenario_action WHERE run_id = %s "
            "ORDER BY id",
            (run_id,),
        ).fetchall()
    assert [(kind, detail) for kind, _, detail in actions] == [
        ("clock", '{"speed": 60, "paused": false}'),
        ("clock", '{"speed": 60, "paused": true}'),
    ]


def test_yamcs_follows_when_a_pass_holds_the_clock_and_lets_it_go(database_url, services):
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=FakeYamcs(lambda: NOW),
        scenario_services=services,
        scenario_every_s=0.02,
    )
    with TestClient(app) as client:
        start(client)
        client.put("/scenario-runs/active/clock", json={"speed": 60, "paused": False})
        services.hold(True)
        time.sleep(0.15)
        services.hold(False)
        time.sleep(0.15)

    yamcs_speeds = [call[2] for call in services.calls if call[0] == "set_yamcs_time"]
    assert yamcs_speeds == [1, 60, 1, 60]


def test_the_predicted_passes_are_given_to_the_simulator_once_they_are_in(database_url, services):
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=FakeYamcs(lambda: NOW),
        scenario_services=services,
        scenario_every_s=0.02,
    )
    aos = datetime(2026, 10, 29, 23, 46, tzinfo=UTC)
    with TestClient(app) as client:
        start(client)
        time.sleep(0.1)
        before = [call for call in services.calls if call[0] == "set_windows"]
        services.windows = [(aos, aos + timedelta(minutes=4))]
        time.sleep(0.1)

    assert before == []
    assert ("set_windows", 1) in services.calls


def live_ops(database_url, services, yamcs: FakeYamcs, flight_dynamics: FakeFlightDynamics):
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=flight_dynamics,
            yamcs=yamcs,
            now=lambda: NOW,
            scenario_services=services,
            scenario_every_s=3600,
        )
    )


RECEIVED = datetime(2026, 10, 31, 9, 20, tzinfo=UTC)
LIVE_VALUES = {"BAT_SOC": 78.5, "OBC_MODE": "SAFE", "ADCS_MODE": "SUN", "HEATER_MODE": "AUTO"}


def test_a_run_starts_from_the_live_missions_newest_values_and_element_set(database_url, services):
    yamcs = FakeYamcs(lambda: NOW)
    yamcs.received = {
        name: ReceivedValue(value=value, received_at=RECEIVED)
        for name, value in LIVE_VALUES.items()
    }
    flight_dynamics = FakeFlightDynamics()
    flight_dynamics.in_use = ElementSetInUse(
        omm={"OBJECT_NAME": "BALKAN-2", "EPOCH": "2026-10-30T17:18:09.980640"},
        fetched_at=datetime(2026, 10, 31, 8, 1, tzinfo=UTC),
    )
    with live_ops(database_url, services, yamcs, flight_dynamics) as client:
        shown = client.get("/scenario-runs/live-start").json()
        started = client.post(
            "/scenario-runs", json={"scenario_id": "quiet-day", "start": "live"}
        ).json()

    assert shown["problem"] is None
    assert shown["epoch"] == "2026-10-31T11:00:00Z"
    assert [(value["parameter"], value["value"]) for value in shown["values"]] == [
        ("BAT_SOC", 78.5),
        ("OBC_MODE", "SAFE"),
        ("ADCS_MODE", "SUN"),
        ("HEATER_MODE", "AUTO"),
    ]
    assert started["started_from"] == "live"
    assert started["clock_start"] == "2026-10-31T11:00:00Z"
    assert started["scenario"]["start"]["state_of_charge_pct"] == 78.5
    assert services.calls[1] == ("load", "2026-10-31T11:00:00+00:00", "SAFE")


def test_a_value_never_received_refuses_a_start_from_the_live_mission(database_url, services):
    yamcs = FakeYamcs(lambda: NOW)
    yamcs.received = {
        name: ReceivedValue(value=value, received_at=RECEIVED)
        for name, value in LIVE_VALUES.items()
        if name != "HEATER_MODE"
    }
    flight_dynamics = FakeFlightDynamics()
    flight_dynamics.in_use = ElementSetInUse(
        omm={"EPOCH": "2026-10-30T17:18:09.980640"}, fetched_at=RECEIVED
    )
    with live_ops(database_url, services, yamcs, flight_dynamics) as client:
        shown = client.get("/scenario-runs/live-start").json()
        refused = client.post("/scenario-runs", json={"scenario_id": "quiet-day", "start": "live"})

    assert shown["problem"] == "HEATER_MODE has never been received"
    assert refused.status_code == 409
    assert services.calls == []
