"""The Sentinel-2 View of each downlinked Image: fetched once it is down, kept, and served."""

import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.earth_search import Scene
from thrax.ops.images import CAPTURE_REPORT, FILE_LIST
from thrax.ops.sentinel_view import SceneUnreadable
from thrax.ops.tests.fakes import (
    FakeFlightDynamics,
    FakeScenarioServices,
    FakeSentinel2,
    FakeStations,
    FakeYamcs,
    NoStations,
)
from thrax.ops.tests.test_images import capture_report, command, file_list_part, transfer

NOW = datetime(2026, 10, 31, 14, 30, tzinfo=UTC)
SCENARIO_NOW = datetime(2026, 10, 29, 23, 46, tzinfo=UTC)
CAPTURED_AT = NOW - timedelta(hours=3)


def scene(
    name: str,
    *,
    west: float = 22.2,
    east: float = 23.6,
    at: datetime = datetime(2026, 10, 21, 9, 28, tzinfo=UTC),
    overpass: str | None = None,
) -> Scene:
    """A scene from `west` to `east` over Sofia's latitudes, of its own overpass unless told."""
    outline = [(west, 42.3), (east, 42.3), (east, 43.3), (west, 43.3), (west, 42.3)]
    return Scene(
        id=name,
        at=at,
        overpass=overpass or name,
        true_colour_url=f"https://scenes/{name}.tif",
        outlines=[outline],
    )


@pytest.fixture
def yamcs() -> FakeYamcs:
    """One Image captured over Sofia and downlinked whole."""
    yamcs = FakeYamcs(lambda: NOW)
    yamcs.packets = {CAPTURE_REPORT: [capture_report(1, CAPTURED_AT)]}
    yamcs.transfers = [transfer(1, "COMPLETED", NOW - timedelta(minutes=10))]
    return yamcs


@pytest.fixture
def sentinel_2() -> FakeSentinel2:
    sentinel_2 = FakeSentinel2()
    sentinel_2.scenes = [scene("whole")]
    return sentinel_2


def ops(
    database_url,
    yamcs,
    sentinel_2,
    *,
    wall_clock=lambda: NOW,
    run_yamcs=None,
    services=None,
    views_every_s=0.02,
) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs,
            now=lambda: NOW,
            wall_clock=wall_clock,
            scenario_services=services,
            scenario_yamcs=run_yamcs,
            scenario_stations=FakeStations(),
            scenario_flight_dynamics=FakeFlightDynamics(),
            scenario_every_s=3600,
            run_checks_every_s=0.02,
            images_every_s=0.02,
            scene_search=sentinel_2,
            read_view=(sentinel_2 or FakeSentinel2()).read_view,
            views_every_s=views_every_s,
        )
    )


def views_once(client: TestClient, wanted: int = 1, mission: str = "live") -> dict[int, dict]:
    """Each Image's View, once `wanted` of them have an answer or 3 s have passed."""
    deadline = time.monotonic() + 3
    while True:
        images = client.get("/images", params={"mission": mission}).json()
        views = {each["number"]: each["sentinel_view"] for each in images}
        if sum(view is not None for view in views.values()) >= wanted:
            return views
        if time.monotonic() > deadline:
            return views
        time.sleep(0.02)


def test_a_downlinked_image_gets_the_newest_scene_that_holds_it_whole_once(
    database_url, yamcs, sentinel_2
):
    sentinel_2.scenes = [
        scene("partly", west=23.3, at=datetime(2026, 10, 26, 9, 28, tzinfo=UTC)),
        scene("whole"),
        scene("older", at=datetime(2026, 10, 11, 9, 28, tzinfo=UTC)),
    ]

    with ops(database_url, yamcs, sentinel_2) as client:
        views = views_once(client)
        picture = client.get("/images/1/sentinel-view")
        time.sleep(0.2)

    assert views[1] == {
        "fetched_at": "2026-10-31T14:30:00Z",
        "scene": {"id": "whole", "at": "2026-10-21T09:28:00Z", "metres_per_pixel": 10.0},
    }
    assert picture.headers["content-type"] == "image/webp"
    assert picture.content == b"a WebP of https://scenes/whole.tif"
    [(footprint, captured_at)] = sentinel_2.searched
    assert (footprint.latitude_deg, footprint.longitude_deg) == (42.7, 23.32)
    assert (footprint.slant_range_km, footprint.heading_deg) == (512.5, 192.25)
    assert captured_at == CAPTURED_AT
    assert sentinel_2.read == [["https://scenes/whole.tif"]]


def test_before_its_file_downlink_completes_nothing_is_asked(database_url, yamcs, sentinel_2):
    yamcs.transfers = [transfer(1, "RUNNING", NOW - timedelta(minutes=10), received=1_000)]

    with ops(database_url, yamcs, sentinel_2) as client:
        time.sleep(0.3)
        views = views_once(client, 0)
        picture = client.get("/images/1/sentinel-view")

    assert views == {1: None}
    assert picture.status_code == 404
    assert sentinel_2.searched == []


def test_with_no_clear_scene_that_is_kept_and_not_asked_again(database_url, yamcs, sentinel_2):
    sentinel_2.scenes = []
    wall = [NOW]

    with ops(database_url, yamcs, sentinel_2, wall_clock=lambda: wall[0]) as client:
        views = views_once(client)
        wall[0] = NOW + timedelta(hours=1)
        time.sleep(0.2)
        picture = client.get("/images/1/sentinel-view")

    assert views[1] == {"fetched_at": "2026-10-31T14:30:00Z", "scene": None}
    assert picture.status_code == 404
    assert len(sentinel_2.searched) == 1


def test_a_footprint_across_tiles_gets_one_view_joined_from_one_overpass(
    database_url, yamcs, sentinel_2
):
    sentinel_2.scenes = [
        scene("west", east=23.35, overpass="one"),
        scene("east", west=23.3, overpass="one", at=datetime(2026, 10, 21, 9, 27, tzinfo=UTC)),
    ]

    with ops(database_url, yamcs, sentinel_2) as client:
        views = views_once(client)

    assert views[1]["scene"] == {
        "id": "west east",
        "at": "2026-10-21T09:28:00Z",
        "metres_per_pixel": 10.0,
    }
    assert sentinel_2.read == [["https://scenes/west.tif", "https://scenes/east.tif"]]


def test_when_no_overpass_of_the_year_holds_it_whole_there_is_no_clear_scene(
    database_url, yamcs, sentinel_2
):
    sentinel_2.scenes = [scene("west", east=23.35), scene("east", west=23.3)]

    with ops(database_url, yamcs, sentinel_2) as client:
        views = views_once(client)

    assert views[1]["scene"] is None
    assert sentinel_2.read == []


def test_that_is_not_kept_when_part_of_the_years_answer_is_missing(database_url, yamcs, sentinel_2):
    sentinel_2.scenes = [scene("west", east=23.35)]
    sentinel_2.whole_year = False

    with ops(database_url, yamcs, sentinel_2) as client:
        time.sleep(0.3)
        views = views_once(client, 0)

    assert views == {1: None}
    assert len(sentinel_2.searched) == 1


def two_downlinked(yamcs: FakeYamcs) -> None:
    """Add a second Image over Sofia, downlinked too."""
    yamcs.packets = {
        CAPTURE_REPORT: [capture_report(1, CAPTURED_AT), capture_report(2, CAPTURED_AT)]
    }
    yamcs.transfers = [
        transfer(1, "COMPLETED", NOW - timedelta(minutes=10)),
        transfer(2, "COMPLETED", NOW - timedelta(minutes=5)),
    ]


def unreadable() -> None:
    raise SceneUnreadable("no answer")


@pytest.mark.parametrize("down", ["search", "scene"])
def test_while_it_cant_be_read_every_image_waits_five_minutes(
    database_url, yamcs, sentinel_2, down
):
    two_downlinked(yamcs)
    wall = [NOW]
    if down == "search":
        sentinel_2.scenes = None
    else:
        sentinel_2.before_reading = unreadable

    with ops(database_url, yamcs, sentinel_2, wall_clock=lambda: wall[0]) as client:
        time.sleep(0.3)
        wall[0] = NOW + timedelta(minutes=4, seconds=59)
        time.sleep(0.1)
        while_down = views_once(client, 0)
        searched_while_down = len(sentinel_2.searched)
        sentinel_2.scenes = [scene("whole")]
        sentinel_2.before_reading = lambda: None
        wall[0] = NOW + timedelta(minutes=5)
        back = views_once(client, 2)

    assert while_down == {1: None, 2: None}
    assert searched_while_down == 1
    assert [view["scene"]["id"] for view in back.values()] == ["whole", "whole"]


def test_a_round_fetches_one_view(database_url, yamcs, sentinel_2):
    two_downlinked(yamcs)
    with ops(database_url, yamcs, None) as client:
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            images = client.get("/images").json()
            if len(images) == 2 and all(image["downlinked_at"] for image in images):
                break
            time.sleep(0.02)

    with ops(database_url, yamcs, sentinel_2, views_every_s=3600) as client:
        views_once(client)
        time.sleep(0.2)
        views = views_once(client, 0)

    assert sum(view is not None for view in views.values()) == 1
    assert len(sentinel_2.read) == 1


def test_the_api_answers_while_a_scene_is_being_read(database_url, yamcs, sentinel_2):
    go_on = threading.Event()
    sentinel_2.before_reading = lambda: go_on.wait(5)

    with ops(database_url, yamcs, sentinel_2) as client:
        deadline = time.monotonic() + 3
        while not sentinel_2.read and time.monotonic() < deadline:
            time.sleep(0.02)
        during = views_once(client, 0)
        go_on.set()
        after = views_once(client)

    assert during == {1: None}
    assert after[1] is not None


def test_an_image_deleted_onboard_after_it_came_down_still_gets_its_view(
    database_url, yamcs, sentinel_2
):
    sentinel_2.scenes = None
    wall = [NOW]

    with ops(database_url, yamcs, sentinel_2, wall_clock=lambda: wall[0]) as client:
        time.sleep(0.3)
        yamcs.commands = [command("PAYLOAD_DELETE", ["1"], NOW, "COMPLETED")]
        time.sleep(0.2)
        [image] = client.get("/images").json()
        sentinel_2.scenes = [scene("whole")]
        wall[0] = NOW + timedelta(minutes=5)
        views = views_once(client)

    assert image["state"] == "deleted"
    assert views[1]["scene"]["id"] == "whole"


def test_an_image_deleted_before_its_downlink_was_noticed_still_gets_its_view(
    database_url, yamcs, sentinel_2
):
    yamcs.commands = [command("PAYLOAD_DELETE", ["1"], NOW, "COMPLETED")]

    with ops(database_url, yamcs, sentinel_2) as client:
        views = views_once(client)
        [image] = client.get("/images").json()

    assert image["state"] == "deleted"
    assert views[1]["scene"]["id"] == "whole"


def test_a_runs_image_gets_its_view_in_the_run_and_never_on_the_live_mission(
    database_url, sentinel_2
):
    run_yamcs = FakeYamcs(lambda: SCENARIO_NOW)
    services = FakeScenarioServices()
    live_yamcs = FakeYamcs(lambda: NOW)
    live_yamcs.packets = {CAPTURE_REPORT: [capture_report(1, CAPTURED_AT)]}
    with ops(
        database_url, live_yamcs, sentinel_2, run_yamcs=run_yamcs, services=services
    ) as client:
        run = client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()
        mission = str(run["id"])
        first = services.loaded[-1]["first_transaction"]
        run_yamcs.packets = {CAPTURE_REPORT: [capture_report(1, SCENARIO_NOW - timedelta(hours=1))]}
        completed = transfer(1, "COMPLETED", SCENARIO_NOW - timedelta(minutes=10))
        run_yamcs.transfers = [completed.model_copy(update={"transaction": first})]
        views = views_once(client, mission=mission)
        picture = client.get("/images/1/sentinel-view", params={"mission": mission})
        live = client.get("/images/1/sentinel-view")
        live_views = views_once(client, 0)

    assert views[1]["scene"]["id"] == "whole"
    assert picture.status_code == 200
    assert live.status_code == 404
    assert live_views == {1: None}


def test_an_image_with_no_footprint_asks_nothing_until_its_capture_report_comes(
    database_url, yamcs, sentinel_2
):
    yamcs.packets = {
        FILE_LIST: [file_list_part(NOW - timedelta(hours=1), 1, 1, [(1, "PAN", CAPTURED_AT)])]
    }

    with ops(database_url, yamcs, sentinel_2) as client:
        time.sleep(0.3)
        without = views_once(client, 0)
        asked_without = len(sentinel_2.searched)
        yamcs.packets[CAPTURE_REPORT] = [capture_report(1, CAPTURED_AT)]
        reported = views_once(client)

    assert without == {1: None}
    assert asked_without == 0
    assert reported[1]["scene"]["id"] == "whole"


def test_an_image_that_missed_the_earth_asks_nothing(database_url, yamcs, sentinel_2):
    yamcs.packets = {CAPTURE_REPORT: [capture_report(1, CAPTURED_AT, on_earth=False)]}

    with ops(database_url, yamcs, sentinel_2) as client:
        time.sleep(0.3)
        views = views_once(client, 0)

    assert views == {1: None}
    assert sentinel_2.searched == []


def test_an_image_whose_scene_keeps_failing_lets_the_others_have_their_views(
    database_url, yamcs, sentinel_2
):
    two_downlinked(yamcs)
    failing_at = CAPTURED_AT + timedelta(minutes=1)
    yamcs.packets = {
        CAPTURE_REPORT: [capture_report(1, CAPTURED_AT), capture_report(2, failing_at)]
    }
    wall = [NOW]

    def fail_for_the_second() -> None:
        if sentinel_2.searched[-1][1] == failing_at:
            raise SceneUnreadable("no answer")

    sentinel_2.before_reading = fail_for_the_second
    with ops(database_url, yamcs, sentinel_2, wall_clock=lambda: wall[0]) as client:
        for minutes in (0, 5, 10, 15):
            wall[0] = NOW + timedelta(minutes=minutes)
            time.sleep(0.3)
        views = views_once(client)

    assert views[1]["scene"]["id"] == "whole"
    assert views[2] is None
    tries = [captured_at for _, captured_at in sentinel_2.searched]
    assert tries.count(CAPTURED_AT) == 1
    assert tries.count(failing_at) >= 2


@pytest.mark.parametrize("longitude", [179.99, -179.99])
def test_a_footprint_across_the_180_line_has_no_clear_scene(
    database_url, yamcs, sentinel_2, longitude
):
    yamcs.packets = {CAPTURE_REPORT: [capture_report(1, CAPTURED_AT, place=(-16.8, longitude))]}

    with ops(database_url, yamcs, sentinel_2) as client:
        views = views_once(client)

    assert views[1] is not None and views[1]["scene"] is None
    assert sentinel_2.searched == []


def test_an_image_deleted_onboard_keeps_its_view(database_url, yamcs, sentinel_2):
    with ops(database_url, yamcs, sentinel_2) as client:
        before = views_once(client)
        yamcs.commands = [command("PAYLOAD_DELETE", ["1"], NOW, "COMPLETED")]
        time.sleep(0.3)
        [image] = client.get("/images").json()
        picture = client.get("/images/1/sentinel-view")

    assert image["state"] == "deleted"
    assert image["sentinel_view"] == before[1]
    assert picture.status_code == 200


def test_a_view_not_fetched_before_its_run_ended_still_arrives(database_url, sentinel_2):
    run_yamcs = FakeYamcs(lambda: SCENARIO_NOW)
    services = FakeScenarioServices()
    wall = [NOW]
    sentinel_2.scenes = None
    with ops(
        database_url,
        FakeYamcs(lambda: NOW),
        sentinel_2,
        wall_clock=lambda: wall[0],
        run_yamcs=run_yamcs,
        services=services,
    ) as client:
        mission = str(client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()["id"])
        run_yamcs.packets = {CAPTURE_REPORT: [capture_report(1, SCENARIO_NOW - timedelta(hours=1))]}
        completed = transfer(1, "COMPLETED", SCENARIO_NOW - timedelta(minutes=10))
        first = services.loaded[-1]["first_transaction"]
        run_yamcs.transfers = [completed.model_copy(update={"transaction": first})]
        deadline = time.monotonic() + 3
        while not sentinel_2.searched and time.monotonic() < deadline:
            time.sleep(0.02)
        during = views_once(client, 0, mission)
        ended = client.post("/scenario-runs/active/end")
        sentinel_2.scenes = [scene("whole")]
        wall[0] = NOW + timedelta(minutes=5)
        after = views_once(client, mission=mission)
        live = client.get("/images").json()

    assert during == {1: None}
    assert ended.status_code == 200
    assert after[1]["scene"]["id"] == "whole"
    assert live == []


def test_a_downlink_noticed_after_a_file_list_without_the_image_still_counts(
    database_url, yamcs, sentinel_2
):
    yamcs.packets[FILE_LIST] = [file_list_part(NOW - timedelta(minutes=5), 1, 1, [])]
    completed, yamcs.transfers = yamcs.transfers, None

    with ops(database_url, yamcs, sentinel_2) as client:
        time.sleep(0.3)
        [gone] = client.get("/images").json()
        yamcs.transfers = completed
        views = views_once(client)
        [image] = client.get("/images").json()

    assert (gone["state"], gone["downlinked_at"]) == ("deleted", None)
    assert views[1]["scene"]["id"] == "whole"
    assert (image["state"], image["downlinked_at"]) == ("deleted", "2026-10-31T14:30:00Z")
