"""Earth Search: the question Thrax asks it, and the scene it takes from the answer."""

import json
from datetime import UTC, datetime

import httpx2
import pytest

from thrax.ops.earth_search import ClearScenes, EarthSearchClient, Scene, newest_whole
from thrax.ops.sentinel_view import ImageFootprint
from thrax.ops.tests.recorded_earth_search import CHENGDU_YEAR, SOFIA_YEAR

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
        "limit": 250,
    }
    # A 19.42 km square: 0.0874° of latitude and 0.1185° of longitude each way.
    assert ring[0] == ring[-1] and len(ring) == 5
    assert sorted({round(longitude, 2) for longitude, _ in ring}) == [23.2, 23.44]
    assert sorted({round(latitude, 2) for _, latitude in ring}) == [42.61, 42.79]
    assert scenes is not None and scenes.whole_year
    assert [scene.id for scene in scenes.newest_first][:2] == [
        "S2B_T34TFN_20261213T092313_L2A",
        "S2B_T34TGN_20261213T092313_L2A",
    ]
    assert scenes.newest_first[0].at == datetime(2026, 12, 13, 9, 28, 40, 232000, tzinfo=UTC)
    assert scenes.newest_first[0].true_colour_url.endswith("S2B_T34TFN_20261213T092313_L2A/TCI.tif")


@pytest.mark.parametrize(
    ("status", "body"),
    [(502, "Bad gateway"), (200, "<html>"), (200, '{"numberMatched": 1, "features": [{"id": 1}]}')],
)
def test_a_refusal_or_an_answer_it_cant_read_is_not_now(status, body):
    assert client_answering(status, body, []).clear_scenes(SOFIA, CAPTURED_AT) is None


def test_a_scene_it_cant_read_is_left_out_and_the_rest_are_kept():
    elsewhere = json.loads(json.dumps(SOFIA_YEAR))
    elsewhere["features"][0]["assets"]["visual"]["href"] = "https://example.com/TCI.tif"
    del elsewhere["features"][1]["assets"]["visual"]

    scenes = client_answering(200, json.dumps(elsewhere), []).clear_scenes(SOFIA, CAPTURED_AT)

    assert scenes is not None and not scenes.whole_year
    assert [scene.id for scene in scenes.newest_first] == [
        "S2B_T34TFN_20261203T092253_L2A",
        "S2B_T34TGN_20261203T092253_L2A",
    ]


def test_no_scenes_at_all_is_an_answer():
    found = client_answering(200, '{"numberMatched": 0, "features": []}', []).clear_scenes(
        SOFIA, CAPTURED_AT
    )

    assert found == ClearScenes(newest_first=[], whole_year=True)


def test_an_answer_cut_short_is_not_the_whole_year():
    cut_short = SOFIA_YEAR | {"numberMatched": 300}

    found = client_answering(200, json.dumps(cut_short), []).clear_scenes(SOFIA, CAPTURED_AT)

    assert found is not None and not found.whole_year


def test_an_answer_that_doesnt_say_how_many_matched_isnt_trusted():
    assert client_answering(200, '{"features": []}', []).clear_scenes(SOFIA, CAPTURED_AT) is None


def test_a_timeout_is_not_now():
    def too_slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("no answer", request=request)

    client = EarthSearchClient(
        "https://earth-search.test/v1", transport=httpx2.MockTransport(too_slow)
    )

    assert client.clear_scenes(SOFIA, CAPTURED_AT) is None


def found_in(answer: dict, footprint: ImageFootprint) -> list[str] | None:
    """The scenes taken for `footprint` from a recorded answer."""
    scenes = client_answering(200, json.dumps(answer), []).clear_scenes(footprint, CAPTURED_AT)
    assert scenes is not None
    view = newest_whole(scenes.newest_first, footprint)
    return None if view is None else [scene.id for scene in view]


def test_one_tile_that_holds_the_whole_footprint_is_taken_alone():
    # T34TGN of the same overpass reaches west to 23.43° E, over this footprint's eastern edge.
    touched_by_two = ImageFootprint(42.7, 23.4, slant_range_km=500, heading_deg=0)

    assert found_in(SOFIA_YEAR, SOFIA) == ["S2B_T34TFN_20261213T092313_L2A"]
    assert found_in(SOFIA_YEAR, touched_by_two) == ["S2B_T34TFN_20261213T092313_L2A"]


def test_tiles_of_one_overpass_are_taken_together_when_none_holds_the_footprint():
    between = ImageFootprint(42.7, 23.5, slant_range_km=2000, heading_deg=0)

    assert found_in(SOFIA_YEAR, between) == [
        "S2B_T34TFN_20261213T092313_L2A",
        "S2B_T34TGN_20261213T092313_L2A",
    ]


CHENGDU = ImageFootprint(30.66, 104.06, slant_range_km=520, heading_deg=192)


def test_chengdu_gets_the_newest_overpass_whose_tiles_hold_it():
    # Its corners lie in three tiles. The 20 Oct overpass is newer, but only partly filled.
    assert found_in(CHENGDU_YEAR, CHENGDU) == [
        "S2B_T48RUU_20260905T035011_L2A",
        "S2B_T48RVU_20260905T035011_L2A",
        "S2B_T48RVV_20260905T035011_L2A",
    ]


def only(*scene_ids: str) -> dict:
    """Chengdu's answer with only these scenes in it."""
    features = [each for each in CHENGDU_YEAR["features"] if each["id"] in scene_ids]
    assert len(features) == len(scene_ids)
    return {"numberMatched": len(features), "features": features}


def test_tiles_of_different_overpasses_are_never_put_together():
    mixed = only(
        "S2B_T48RUU_20260905T035011_L2A",
        "S2A_T48RVU_20260902T035800_L2A",
        "S2B_T48RVV_20260905T035011_L2A",
    )

    assert found_in(mixed, CHENGDU) is None


def test_tiles_that_hold_every_corner_but_leave_a_hole_between_are_passed_over():
    # Turned 45°, the square's corners point north, east, south and west, each into one of three
    # tiles; the middle of its north-west side lies in the fourth.
    hole_in_the_north_west = ImageFootprint(30.69, 104.0, slant_range_km=520, heading_deg=45)
    three = only(
        "S2C_T48RUU_20260722T035831_L2A",
        "S2C_T48RVU_20260722T035831_L2A",
        "S2C_T48RVV_20260722T035831_L2A",
    )

    corners = hole_in_the_north_west.corners()
    scenes = client_answering(200, json.dumps(three), []).clear_scenes(
        hole_in_the_north_west, CAPTURED_AT
    )
    assert scenes is not None
    assert all(any(tile.covers(*each) for tile in scenes.newest_first) for each in corners)
    assert found_in(three, hole_in_the_north_west) is None
    assert len(found_in(CHENGDU_YEAR, hole_in_the_north_west) or []) == 4


def test_a_partly_filled_scene_is_passed_over_for_an_older_whole_one():
    # The 20 Oct scene of this tile is a triangle that ends west of 104.2° E here.
    east_of_the_edge = ImageFootprint(30.3, 104.4, slant_range_km=520, heading_deg=192)

    assert found_in(CHENGDU_YEAR, east_of_the_edge) == ["S2B_T48RVU_20260902T034240_L2A"]


def test_a_wide_footprint_is_checked_as_closely_as_a_narrow_one():
    # A 97 km square: a tenth of its side would step over a strip of missing ground 5 km wide.
    wide = ImageFootprint(42.7, 23.32, slant_range_km=2500, heading_deg=0)

    def strip(west: float, east: float, name: str) -> Scene:
        ring = [(west, 41.0), (east, 41.0), (east, 44.0), (west, 44.0), (west, 41.0)]
        at = datetime(2026, 12, 1, tzinfo=UTC)
        return Scene(name, at, overpass="one", true_colour_url="", outlines=[ring])

    # The missing strip runs from 23.36° to 23.42° E, between two of eleven even steps.
    assert newest_whole([strip(22.0, 23.36, "west"), strip(23.42, 25.0, "east")], wide) is None
    assert newest_whole([strip(22.0, 23.40, "west"), strip(23.38, 25.0, "east")], wide) is not None
