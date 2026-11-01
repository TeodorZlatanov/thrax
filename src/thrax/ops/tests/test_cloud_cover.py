"""Cloud cover (D30): each Image's real cloud cover from Open-Meteo, asked once and cached."""

import time
from datetime import UTC, date, datetime, timedelta

import httpx2
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.cloud_cover import OpenMeteoClient, Place
from thrax.ops.images import CAPTURE_REPORT
from thrax.ops.tests.fakes import FakeCloudCover, FakeFlightDynamics, FakeYamcs, NoStations
from thrax.ops.tests.recorded_open_meteo import A_DAY_TOO_LATE, CHENGDU_30_OCT
from thrax.ops.tests.test_images import capture_report

NOW = datetime(2026, 10, 31, 14, 30, tzinfo=UTC)
SOFIA = Place.of(42.7, 23.32)
CHENGDU = Place.of(30.66, 104.07)


def client_answering(status: int, body: str, asked: list[httpx2.Request]) -> OpenMeteoClient:
    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        return httpx2.Response(status, text=body, headers={"content-type": "application/json"})

    return OpenMeteoClient("https://open-meteo.test", transport=httpx2.MockTransport(answer))


def test_the_client_asks_for_one_rounded_place_and_day_and_reads_each_hour():
    asked: list[httpx2.Request] = []
    client = client_answering(200, CHENGDU_30_OCT, asked)

    hours = client.hourly_cloud_cover(CHENGDU, date(2026, 10, 30))

    [request] = asked
    assert (request.url.host, request.url.path) == ("open-meteo.test", "/v1/archive")
    assert dict(request.url.params) == {
        "latitude": "30.7",
        "longitude": "104.1",
        "start_date": "2026-10-30",
        "end_date": "2026-10-30",
        "hourly": "cloud_cover",
        "timezone": "GMT",
    }
    assert hours is not None and len(hours) == 24
    assert hours[datetime(2026, 10, 30, 3, tzinfo=UTC)] == 27.0
    assert hours[datetime(2026, 10, 30, 23, tzinfo=UTC)] == 88.0


@pytest.mark.parametrize(
    ("status", "body"),
    [(400, A_DAY_TOO_LATE), (200, '{"hourly": {"time": ["2026-10-30T00:00"]}}'), (200, "<html>")],
)
def test_a_refusal_or_an_answer_it_cant_read_is_not_now(status, body):
    assert client_answering(status, body, []).hourly_cloud_cover(SOFIA, date(2026, 10, 30)) is None


def test_a_timeout_is_not_now():
    def too_slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("no answer", request=request)

    client = OpenMeteoClient("https://open-meteo.test", transport=httpx2.MockTransport(too_slow))

    assert client.hourly_cloud_cover(SOFIA, date(2026, 10, 30)) is None


def test_a_place_is_rounded_to_the_nearest_tenth_a_half_upwards():
    assert Place.of(104.05, -37.3422) == Place(1041, -373)
    assert Place.of(169.2469, -38.05) == Place(1692, -380)


def test_an_hour_missing_from_the_answer_is_left_out():
    body = (
        '{"hourly": {"time": ["2026-10-30T00:00", "2026-10-30T01:00"], "cloud_cover": [5, null]}}'
    )

    hours = client_answering(200, body, []).hourly_cloud_cover(SOFIA, date(2026, 10, 30))

    assert hours == {datetime(2026, 10, 30, tzinfo=UTC): 5.0}


def ops(database_url, yamcs, cloud_cover, wall_clock=lambda: NOW) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs,
            now=lambda: NOW,
            images_every_s=0.02,
            cloud_cover=cloud_cover,
            cloud_cover_every_s=0.02,
            wall_clock=wall_clock,
        )
    )


def covers_once(client: TestClient, wanted: int) -> dict[int, float | None]:
    """Each Image's cloud cover, once `wanted` of them have one or 3 s have passed."""
    deadline = time.monotonic() + 3
    while True:
        covers = {each["number"]: each["cloud_cover_pct"] for each in client.get("/images").json()}
        known = [cover for cover in covers.values() if cover is not None]
        if len(known) >= wanted or time.monotonic() > deadline:
            return covers
        time.sleep(0.02)


def sofia_day(hour: int, cover: float) -> dict[datetime, float]:
    return {datetime(2026, 10, 31, each, tzinfo=UTC): float(each) for each in range(24)} | {
        datetime(2026, 10, 31, hour, tzinfo=UTC): cover
    }


def test_an_image_gets_its_hours_cloud_cover_and_a_second_there_is_served_from_the_cache(
    database_url,
):
    yamcs = FakeYamcs(lambda: NOW)
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, datetime(2026, 10, 31, 11, 20, tzinfo=UTC)),
            capture_report(2, datetime(2026, 10, 31, 11, 50, tzinfo=UTC)),
        ]
    }
    cloud_cover = FakeCloudCover()
    cloud_cover.answers[(SOFIA, date(2026, 10, 31))] = sofia_day(11, 34.0)

    with ops(database_url, yamcs, cloud_cover) as client:
        covers = covers_once(client, 2)

    assert covers == {1: 34.0, 2: 34.0}
    assert cloud_cover.asked == [(SOFIA, date(2026, 10, 31))]


def test_while_open_meteo_cant_be_reached_it_is_unknown_and_fills_in_later(database_url):
    yamcs = FakeYamcs(lambda: NOW)
    yamcs.packets = {CAPTURE_REPORT: [capture_report(1, datetime(2026, 10, 31, 11, tzinfo=UTC))]}
    cloud_cover = FakeCloudCover()
    wall = [NOW]

    with ops(database_url, yamcs, cloud_cover, wall_clock=lambda: wall[0]) as client:
        unknown = covers_once(client, 1)
        asked_while_down = len(cloud_cover.asked)
        cloud_cover.answers[(SOFIA, date(2026, 10, 31))] = sofia_day(11, 62.0)
        wall[0] = NOW + timedelta(minutes=6)
        known = covers_once(client, 1)

    assert unknown == {1: None}
    # Backing off, it asked once, not once a round.
    assert asked_while_down == 1
    assert known == {1: 62.0}


def test_an_hour_not_yet_over_and_an_image_of_no_ground_are_never_asked(database_url):
    yamcs = FakeYamcs(lambda: NOW)
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, datetime(2026, 10, 31, 14, 10, tzinfo=UTC)),
            capture_report(2, datetime(2026, 10, 31, 12, tzinfo=UTC), on_earth=False),
        ]
    }
    cloud_cover = FakeCloudCover()

    with ops(database_url, yamcs, cloud_cover) as client:
        covers = covers_once(client, 1)

    assert covers == {1: None, 2: None}
    assert cloud_cover.asked == []
