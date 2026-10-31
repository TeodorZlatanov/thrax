"""The Image catalogue: each Image a capture report tells of, kept by mission."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.images import CAPTURE_REPORT
from thrax.ops.tests.fakes import (
    FakeFlightDynamics,
    FakeScenarioServices,
    FakeStations,
    FakeYamcs,
    NoStations,
)
from thrax.ops.yamcs_client import ArchivedPacket, ReceivedValue

NOW = datetime(2026, 10, 31, 14, 30, tzinfo=UTC)
SCENARIO_NOW = datetime(2026, 10, 29, 23, 46, tzinfo=UTC)


def capture_report(
    number: int, at: datetime, *, bands: str = "PAN", on_earth: bool = True
) -> tuple[ArchivedPacket, dict[str, object]]:
    """A capture report as Yamcs lists and extracts it."""
    return (
        ArchivedPacket(generated_at=at, sequence_number=1000 + number),
        {
            "IMAGE_NUMBER": number,
            "IMAGE_BANDS": bands,
            "IMAGE_SIZE": 25_000_000 if bands == "PAN" else 200_000_000,
            "IMAGE_ON_EARTH": "ON_EARTH" if on_earth else "OFF_EARTH",
            "IMAGE_LAT": 42.7 if on_earth else 0.0,
            "IMAGE_LON": 23.32 if on_earth else 0.0,
            "IMAGE_RANGE": 512.5 if on_earth else 0.0,
            "IMAGE_HEADING": 192.25 if on_earth else 0.0,
            "IMAGE_RATE": 0.0625,
            "IMAGE_POINT_ERR": 0.5,
            "IMAGE_ADCS_MODE": "NADIR",
        },
    )


@pytest.fixture
def yamcs() -> FakeYamcs:
    return FakeYamcs(lambda: NOW)


@pytest.fixture
def run_yamcs() -> FakeYamcs:
    return FakeYamcs(lambda: SCENARIO_NOW)


def ops(database_url, yamcs, run_yamcs=None, services=None) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs,
            now=lambda: NOW,
            scenario_services=services,
            scenario_yamcs=run_yamcs,
            scenario_stations=FakeStations(),
            scenario_flight_dynamics=FakeFlightDynamics(),
            scenario_every_s=3600,
            run_checks_every_s=0.02,
            images_every_s=0.02,
        )
    )


def images_once(client: TestClient, count: int, mission: str = "live") -> list[dict]:
    """The catalogue, once it holds `count` Images or 3 s have passed."""
    deadline = time.monotonic() + 3
    while True:
        images = client.get("/images", params={"mission": mission}).json()
        if len(images) >= count or time.monotonic() > deadline:
            return images
        time.sleep(0.02)


def test_each_capture_report_adds_its_image_once_newest_first(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=3)),
            capture_report(2, NOW - timedelta(hours=1), bands="ALL"),
        ]
    }

    with ops(database_url, yamcs) as client:
        images = images_once(client, 2)
        time.sleep(0.1)
        again = client.get("/images").json()

    assert [image["file_name"] for image in images] == ["IMG-000002-ALL", "IMG-000001-PAN"]
    assert images[1] == {
        "number": 1,
        "file_name": "IMG-000001-PAN",
        "captured_at": "2026-10-31T11:30:00Z",
        "size_bytes": 25_000_000,
        "bands": "PAN",
        "latitude_deg": 42.7,
        "longitude_deg": 23.32,
        "slant_range_km": 512.5,
        "heading_deg": 192.25,
        "body_rate_deg_s": 0.0625,
        "pointing_error_deg": 0.5,
        "adcs_mode": "NADIR",
        "state": "onboard",
        "deleted_at": None,
    }
    assert again == images
    assert yamcs.extracted == 2


def test_an_image_pointed_off_the_earth_has_no_footprint(database_url, yamcs):
    yamcs.packets = {CAPTURE_REPORT: [capture_report(3, NOW, on_earth=False)]}

    with ops(database_url, yamcs) as client:
        [image] = images_once(client, 1)

    assert [image[key] for key in ("latitude_deg", "longitude_deg", "slant_range_km")] == [
        None,
        None,
        None,
    ]


def test_a_report_that_comes_down_later_still_adds_its_image(database_url, yamcs):
    yamcs.packets = {CAPTURE_REPORT: [capture_report(2, NOW - timedelta(minutes=5))]}

    with ops(database_url, yamcs) as client:
        images_once(client, 1)
        yamcs.packets[CAPTURE_REPORT].insert(0, capture_report(1, NOW - timedelta(hours=2)))
        images = images_once(client, 2)

    assert [image["number"] for image in images] == [2, 1]


def test_with_yamcs_unreadable_the_catalogue_stays_as_it_was(database_url, yamcs):
    yamcs.packets = None

    with ops(database_url, yamcs) as client:
        time.sleep(0.1)
        images = client.get("/images").json()

    assert images == []


def test_a_runs_images_are_its_own(database_url, yamcs, run_yamcs):
    services = FakeScenarioServices()
    yamcs.packets = {CAPTURE_REPORT: [capture_report(1, NOW)]}
    run_yamcs.packets = {CAPTURE_REPORT: [capture_report(1, SCENARIO_NOW, bands="ALL")]}

    with ops(database_url, yamcs, run_yamcs, services) as client:
        mission = str(client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()["id"])
        run = images_once(client, 1, mission)
        live = images_once(client, 1)

    assert [image["file_name"] for image in run] == ["IMG-000001-ALL"]
    assert [image["file_name"] for image in live] == ["IMG-000001-PAN"]


def test_the_payload_store_is_the_newest_live_housekeepings(database_url, yamcs):
    received = NOW - timedelta(seconds=2)
    yamcs.received = {
        "PAYLOAD_USED_MB": ReceivedValue(value=3_225, received_at=received),
        "PAYLOAD_FILL_PCT": ReceivedValue(value=2.52, received_at=received),
        "PAYLOAD_FILES": ReceivedValue(value=40, received_at=received),
    }

    with ops(database_url, yamcs) as client:
        store = client.get("/payload-store").json()
        yamcs.received = {}
        none_yet = client.get("/payload-store").json()

    assert store == {
        "used_mb": 3_225,
        "fill_pct": 2.52,
        "files": 40,
        "received_at": "2026-10-31T14:29:58Z",
    }
    assert none_yet == {"used_mb": None, "fill_pct": None, "files": None, "received_at": None}
