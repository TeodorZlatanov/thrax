"""Earth Search: the question Thrax asks it, and the scene it takes from the answer."""

import json
from datetime import UTC, datetime

import httpx2
import pytest

from thrax.ops.earth_search import EarthSearchClient, Scene, latest_whole
from thrax.ops.sentinel_view import ImageFootprint
from thrax.ops.tests.recorded_earth_search import SOFIA_YEAR

CAPTURED_AT = datetime(2026, 12, 13, 14, 30, tzinfo=UTC)
SOFIA = ImageFootprint(42.7, 23.32, slant_range_km=500, heading_deg=0)


def client_answering(status: int, body: str, asked: list[httpx2.Request]) -> EarthSearchClient:
    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        return httpx2.Response(status, text=body, headers={"content-type": "application/json"})

    return EarthSearchClient("https://earth-search.test/v1", transport=httpx2.MockTransport(answer))


def test_it_asks_for_clear_scenes_of_the_footprint_in_the_year_up_to_the_capture():
    asked: list[httpx2.Request] = []

    scenes = client_answering(200, json.dumps(SOFIA_YEAR), asked).clear_scenes(SOFIA, CAPTURED_AT)

    [request] = asked
    assert (request.method, str(request.url)) == ("POST", "https://earth-search.test/v1/search")
    question = json.loads(request.content)
    ring = question.pop("intersects")["coordinates"][0]
    assert question == {
        "collections": ["sentinel-2-c1-l2a"],
        "datetime": "2025-12-13T14:30:00Z/2026-12-13T14:30:00Z",
        "query": {"eo:cloud_cover": {"lt": 10}},
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        "limit": 50,
    }
    # A 19.42 km square: 0.0874° of latitude and 0.1185° of longitude each way.
    assert ring[0] == ring[-1] and len(ring) == 5
    assert sorted({round(longitude, 2) for longitude, _ in ring}) == [23.2, 23.44]
    assert sorted({round(latitude, 2) for _, latitude in ring}) == [42.61, 42.79]
    assert scenes is not None
    assert [scene.id for scene in scenes][:2] == [
        "S2B_T34TFN_20261213T092313_L2A",
        "S2B_T34TGN_20261213T092313_L2A",
    ]
    assert scenes[0].at == datetime(2026, 12, 13, 9, 28, 40, 232000, tzinfo=UTC)
    assert scenes[0].true_colour_url.endswith("S2B_T34TFN_20261213T092313_L2A/TCI.tif")


@pytest.mark.parametrize(
    ("status", "body"), [(502, "Bad gateway"), (200, "<html>"), (200, '{"features": [{"id": 1}]}')]
)
def test_a_refusal_or_an_answer_it_cant_read_is_not_now(status, body):
    assert client_answering(status, body, []).clear_scenes(SOFIA, CAPTURED_AT) is None


def test_a_scene_it_cant_read_is_left_out_and_the_rest_are_kept():
    elsewhere = json.loads(json.dumps(SOFIA_YEAR))
    elsewhere["features"][0]["assets"]["visual"]["href"] = "https://example.com/TCI.tif"
    del elsewhere["features"][1]["assets"]["visual"]

    scenes = client_answering(200, json.dumps(elsewhere), []).clear_scenes(SOFIA, CAPTURED_AT)

    assert scenes is not None
    assert [scene.id for scene in scenes] == [
        "S2B_T34TFN_20261203T092253_L2A",
        "S2B_T34TGN_20261203T092253_L2A",
    ]


def test_no_scenes_at_all_is_an_answer():
    assert client_answering(200, '{"features": []}', []).clear_scenes(SOFIA, CAPTURED_AT) == []


def test_a_timeout_is_not_now():
    def too_slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("no answer", request=request)

    client = EarthSearchClient(
        "https://earth-search.test/v1", transport=httpx2.MockTransport(too_slow)
    )

    assert client.clear_scenes(SOFIA, CAPTURED_AT) is None


def recorded_scenes() -> list[Scene]:
    scenes = client_answering(200, json.dumps(SOFIA_YEAR), []).clear_scenes(SOFIA, CAPTURED_AT)
    assert scenes is not None
    return scenes


def test_the_newest_scene_that_holds_the_whole_footprint_is_taken():
    newest = latest_whole(recorded_scenes(), SOFIA)

    assert newest is not None and newest.id == "S2B_T34TFN_20261213T092313_L2A"


def test_a_scene_holding_only_part_of_the_footprint_is_passed_over():
    # East of Sofia at 23.9° E the footprint leaves T34TFN, which ends near 23.56° E, for T34TGN.
    east = ImageFootprint(42.7, 23.9, slant_range_km=500, heading_deg=0)
    between = ImageFootprint(42.7, 23.5, slant_range_km=2000, heading_deg=0)

    found = latest_whole(recorded_scenes(), east)

    assert found is not None and found.id == "S2B_T34TGN_20261213T092313_L2A"
    assert latest_whole(recorded_scenes(), between) is None
