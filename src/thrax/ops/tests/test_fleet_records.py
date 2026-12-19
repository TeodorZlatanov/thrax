"""Records of several spacecraft: kept apart, read together for a shift, kept after retirement."""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from thrax.fleet.registry import BALKAN_1, BALKAN_2, Fleet, FleetSpacecraft, first_fleet
from thrax.ops.app import SpacecraftServices, create_app
from thrax.ops.choice_entries import MadeChoice
from thrax.ops.imaging_plans import image_bytes
from thrax.ops.sentinel_view import ImageFootprint
from thrax.ops.spacecraft_instances import InstanceUnavailable
from thrax.ops.stations_client import InContact
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeStations, FakeYamcs

NOW = datetime(2026, 12, 19, 12, tzinfo=UTC)
BALKAN_1_LIVE = f"live-{BALKAN_1}"


class FakeFleet:
    def __init__(self) -> None:
        self.spacecraft: Fleet | None = first_fleet(NOW)

    def read(self) -> Fleet | None:
        return self.spacecraft

    def retire_balkan_1(self) -> None:
        balkan_2, balkan_1 = first_fleet(NOW)
        self.spacecraft = [balkan_2, balkan_1.model_copy(update={"retired_at": NOW})]


class FakeInstances:
    def __init__(self) -> None:
        self.running: set[str] = set()
        self.down = False

    def keep_running(self, spacecraft: FleetSpacecraft) -> bool:
        if self.down:
            raise InstanceUnavailable("Yamcs can't be read")
        was_running = spacecraft.yamcs_instance in self.running
        self.running.add(spacecraft.yamcs_instance)
        return was_running

    def keep_stopped(self, spacecraft: FleetSpacecraft) -> None:
        self.running.discard(spacecraft.yamcs_instance)


class FakeChoices:
    def __init__(self) -> None:
        self.made: list[MadeChoice] | None = []

    def newest_choices(self) -> list[MadeChoice] | None:
        return self.made


class Ops:
    """The ops service over two spacecraft, each with fakes of its own."""

    def __init__(self, database_url: str) -> None:
        self.fleet, self.instances = FakeFleet(), FakeInstances()
        self.choices = FakeChoices()
        self.balkan_1 = SpacecraftServices(FakeStations(), FakeFlightDynamics(), FakeYamcs())
        self.balkan_1_stations = FakeStations()
        self.app = create_app(
            database_url=database_url,
            stations=FakeStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(),
            now=lambda: NOW,
            fleet=self.fleet,
            instances=self.instances,
            services_of=lambda _spacecraft: SpacecraftServices(
                self.balkan_1_stations, self.balkan_1.flight_dynamics, self.balkan_1.yamcs
            ),
            fleet_every_s=0.02,
            station_choices=self.choices,
        )


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "It never happened"
        time.sleep(0.02)


def _texts(client: TestClient, mission: str) -> list[tuple[str, str]]:
    entries = client.get("/logbook", params={"limit": 20, "mission": mission}).json()
    return [(entry["mission"], entry["text"]) for entry in entries]


def test_each_spacecraft_has_its_logbook_and_the_shift_reads_them_as_one(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        client.post("/logbook/notes", json={"text": "two"})
        client.post("/logbook/notes", params={"mission": BALKAN_1_LIVE}, json={"text": "one"})

        assert _texts(client, "live") == [("live", "two")]
        assert _texts(client, BALKAN_1_LIVE) == [(BALKAN_1_LIVE, "one")]
        assert _texts(client, "fleet") == [(BALKAN_1_LIVE, "one"), ("live", "two")]


def test_an_anomaly_names_its_spacecraft_and_is_read_only_as_its_own(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        opened = client.post(
            "/anomalies", params={"mission": BALKAN_1_LIVE}, json={"title": "Warm battery"}
        ).json()
        path = f"/anomalies/{opened['number']}"

        assert opened["mission"] == BALKAN_1_LIVE
        assert client.get(path).status_code == 404
        assert client.get(path, params={"mission": BALKAN_1_LIVE}).status_code == 200
        [listed] = client.get("/anomalies", params={"mission": "fleet"}).json()
        assert listed["mission"] == BALKAN_1_LIVE


def test_a_procedure_runs_on_each_spacecraft_at_once(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        procedure = client.get("/procedures").json()[0]["id"]
        path = f"/procedures/{procedure}/runs"

        assert client.post(path).status_code == 201
        assert client.post(path, params={"mission": BALKAN_1_LIVE}).status_code == 201
        assert client.post(path).status_code == 409


def test_an_added_spacecraft_gets_its_instance_and_its_passes_logged(database_url: str) -> None:
    ops = Ops(database_url)
    ops.balkan_1_stations.contact = [
        InContact(station_id="svalbard", station_name="Svalbard", aos=NOW - timedelta(minutes=1))
    ]

    with TestClient(ops.app) as client:
        _until(lambda: len(_texts(client, BALKAN_1_LIVE)) == 1)

        assert ops.instances.running == {"thrax-62611"}
        assert _texts(client, "live") == []
        assert client.get("/fleet-status").json() == [
            {"norad_id": BALKAN_1, "ready": True, "problem": None}
        ]


def test_an_instance_yamcs_cannot_make_now_is_made_once_it_can(database_url: str) -> None:
    ops = Ops(database_url)
    ops.instances.down = True

    with TestClient(ops.app) as client:
        _until(lambda: client.get("/fleet-status").json() != [])
        assert client.get("/fleet-status").json()[0]["problem"] == "Yamcs can't be read"
        ops.instances.down = False
        _until(lambda: client.get("/fleet-status").json()[0]["ready"])


def test_a_retired_spacecraft_keeps_its_records_but_takes_no_more(database_url: str) -> None:
    ops = Ops(database_url)

    def add_note(client: TestClient) -> int:
        return client.post(
            "/logbook/notes", params={"mission": BALKAN_1_LIVE}, json={"text": "last light"}
        ).status_code

    with TestClient(ops.app) as client:
        assert add_note(client) == 201
        _until(lambda: ops.instances.running != set())
        ops.fleet.retire_balkan_1()
        _until(lambda: ops.instances.running == set())

        assert add_note(client) == 409
        assert _texts(client, "fleet") == [(BALKAN_1_LIVE, "last light")]


def test_a_station_choice_is_logged_once_for_the_one_that_got_it(database_url: str) -> None:
    ops = Ops(database_url)
    ops.choices.made = [
        MadeChoice(
            station_id="svalbard",
            between=(BALKAN_2, BALKAN_1),
            overlap_start=NOW + timedelta(hours=1),
            chosen=BALKAN_1,
            chosen_at=NOW,
        )
    ]

    with TestClient(ops.app) as client:
        _until(lambda: _texts(client, "fleet") != [])
        time.sleep(0.1)

        assert _texts(client, "fleet") == [
            (
                BALKAN_1_LIVE,
                "SVALBARD given to BALKAN-1-SIM, not BALKAN-2-SIM, from 13:00:00 UTC",
            )
        ]


def test_a_mission_nobody_flies_is_refused(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        assert client.get("/anomalies", params={"mission": "live-12345"}).status_code == 404
        assert client.get("/anomalies", params={"mission": "everything"}).status_code == 422


def test_no_capture_is_planned_for_a_spacecraft_without_an_imager(database_url: str) -> None:
    ops = Ops(database_url)
    ops.fleet.spacecraft = [
        each.model_copy(update={"has_imager": each.norad_id != BALKAN_1})
        for each in first_fleet(NOW)
    ]

    with TestClient(ops.app) as client:
        refused = client.post(
            "/imaging-plans/draft/captures",
            params={"mission": BALKAN_1_LIVE},
            json={"opportunity_id": "any", "bands": "PAN"},
        )

    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "This spacecraft carries no imager.",
    )


def test_the_16u_takes_larger_images_of_less_ground() -> None:
    """An independent hand calculation for the 16U at 500 km.

    Its pixel sees 3.2 um / 1067 mm = 2.999 urad, 1.50 m; 9333 of them are 14.0 km across.
    """
    assert (image_bytes("PAN", "6U"), image_bytes("PAN", "16U")) == (25_000_000, 30_000_000)
    assert image_bytes("ALL", "16U") == 240_000_000
    assert round(ImageFootprint(42.7, 23.3, 500, 0, model="16U").side_m) == 13_995
    assert round(ImageFootprint(42.7, 23.3, 500, 0).side_m) == 19_421
