"""The Logbook's pass entries, from the Ground Station Emulator: AOS and LOS, each written once."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.pass_entries import PassWatcher
from thrax.ops.stations_client import FinishedPass, InContact
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeStations, FakeYamcs
from thrax.ops.tests.watched_checks import WatchedChecks

AOS = datetime(2026, 10, 30, 11, 51, 17, 111892, tzinfo=UTC)
LOS = AOS + timedelta(minutes=8, seconds=37)
DUBBO = InContact(station_id="dubbo", station_name="Dubbo", aos=AOS, frames_received=0)
DUBBO_PASS = FinishedPass(
    station_id="dubbo",
    station_name="Dubbo",
    aos=AOS,
    los=LOS,
    frames_received=516,
    frames_lost=3,
    best_link_margin_db=18.11,
    cut=False,
)


def ops(database_url: str, stations: FakeStations) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=stations,
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(),
            contact_every_s=0.01,
            passes_every_s=0.01,
        )
    )


@pytest.fixture
def logged(monkeypatch: pytest.MonkeyPatch) -> Callable[[TestClient], list[dict]]:
    """Read the day's entries, once a new check of contact and one of the pass log have ended."""
    contact = WatchedChecks(monkeypatch, PassWatcher, "check_contact")
    passes = WatchedChecks(monkeypatch, PassWatcher, "check_passes")

    def read(client: TestClient) -> list[dict]:
        contact.wait_for_one()
        passes.wait_for_one()
        return client.get("/logbook", params={"day": "2026-10-30"}).json()

    return read


def test_a_station_in_contact_gets_one_aos_entry_at_its_pass_start(database_url, logged):
    stations = FakeStations()
    stations.contact = [DUBBO]

    with ops(database_url, stations) as client:
        entries = logged(client)

    assert [
        (entry["at"], entry["text"], entry["subject_kind"], entry["subject_id"])
        for entry in entries
    ] == [("2026-10-30T11:51:17.111892Z", "AOS · DUBBO", "station", "dubbo")]


def test_a_logged_pass_gets_a_los_entry_with_its_totals(database_url, logged):
    stations = FakeStations()
    stations.contact = [DUBBO]
    with ops(database_url, stations) as client:
        logged(client)
        stations.contact = []
        stations.passes = [DUBBO_PASS]
        entries = logged(client)

    assert [(entry["at"], entry["text"]) for entry in entries] == [
        ("2026-10-30T11:59:54.111892Z", "LOS · DUBBO · 516 Frames, 3 lost, best 18.1 dB"),
        ("2026-10-30T11:51:17.111892Z", "AOS · DUBBO"),
    ]


def test_a_pass_missed_while_ops_was_down_gets_both_entries_and_a_cut_one_says_so(
    database_url, logged
):
    stations = FakeStations()
    stations.passes = [DUBBO_PASS.model_copy(update={"cut": True})]

    with ops(database_url, stations) as client:
        entries = logged(client)

    assert [entry["text"] for entry in entries] == [
        "LOS · DUBBO · 516 Frames, 3 lost, best 18.1 dB · cut",
        "AOS · DUBBO",
    ]


def test_polling_again_or_restarting_writes_nothing_new(database_url, logged):
    stations = FakeStations()
    stations.contact = [DUBBO]
    stations.passes = [DUBBO_PASS]

    with ops(database_url, stations) as client:
        first = logged(client)
    with ops(database_url, stations) as client:
        again = logged(client)

    assert len(first) == 2
    assert again == first


def test_an_unreachable_emulator_writes_nothing_and_ops_carries_on(database_url, logged):
    stations = FakeStations()
    stations.contact = None
    stations.passes = None

    with ops(database_url, stations) as client:
        nothing = logged(client)
        stations.contact = [DUBBO]
        recovered = logged(client)

    assert nothing == []
    assert [entry["text"] for entry in recovered] == ["AOS · DUBBO"]


def test_pass_entries_filter_by_kind(database_url, logged):
    stations = FakeStations()
    stations.contact = [DUBBO]

    with ops(database_url, stations) as client:
        logged(client)
        client.post("/logbook/notes", json={"text": "a note"})
        passes = client.get("/logbook", params={"day": "2026-10-30", "kind": "pass"}).json()

    assert [entry["kind"] for entry in passes] == ["pass"]
