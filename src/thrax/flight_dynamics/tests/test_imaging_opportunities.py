"""Areas of Interest and their Imaging Opportunities, checked against Skyfield."""

import math
from datetime import datetime, timedelta

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load, wgs84
from skyfield.framelib import itrs

from thrax.astro.tests.test_sun import EPHEMERIS_FILE
from thrax.flight_dynamics.app import TARGETS_DIRECTORY
from thrax.flight_dynamics.targets import load_targets
from thrax.flight_dynamics.tests.fakes import RECORDED_ELEMENT_SET, RECORDED_EPOCH, FakeSimClock
from thrax.flight_dynamics.tests.test_passes_api import answer_when_ready, flight_dynamics

AN_HOUR_AFTER_EPOCH = RECORDED_EPOCH + timedelta(hours=1)


def area_file(folder, name: str, text: str) -> None:
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.yaml").write_text(text)


@pytest.fixture(scope="module")
def opportunities(tmp_path_factory) -> tuple[dict, dict]:
    """The shipped Areas of Interest's opportunities from the recorded element set, an hour on."""
    store = tmp_path_factory.mktemp("store")
    with flight_dynamics(store, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = answer_when_ready(client, "/imaging-opportunities", "opportunities")
        targets = client.get("/targets").json()
    return answer, targets


def test_the_shipped_areas_of_interest_load_by_priority_with_no_problems(opportunities):
    _, targets = opportunities

    assert [area["id"] for area in targets["areas"]] == [
        "sofia",
        "cape-town",
        "chengdu",
        "kathmandu",
        "hobart",
        "longyearbyen",
        "melbourne",
    ]
    assert targets["problems"] == []
    sofia = targets["areas"][0]
    assert (sofia["name"], sofia["latitude_deg"], sofia["priority"]) == ("Sofia", 42.6977, 1)


def test_each_opportunity_is_sunlit_and_within_30_degrees_by_skyfield(opportunities):
    answer, targets = opportunities
    areas = {area["id"]: area for area in targets["areas"]}
    satrec = Satrec()
    omm.initialize(satrec, RECORDED_ELEMENT_SET)
    timescale = load.timescale()
    satellite = EarthSatellite.from_satrec(satrec, timescale)
    planets = load(str(EPHEMERIS_FILE))
    earth, sun = planets["earth"], planets["sun"]

    found = answer["opportunities"]
    assert answer["off_nadir_limit_deg"] == 30
    assert {"sofia", "cape-town", "melbourne"} <= {each["area_id"] for each in found}
    for each in found:
        area = areas[each["area_id"]]
        place = wgs84.latlon(area["latitude_deg"], area["longitude_deg"])
        best = timescale.from_datetime(datetime.fromisoformat(each["best_at"]))
        spacecraft = satellite.at(best).frame_xyz(itrs).km
        sight = place.itrs_xyz.km - spacecraft
        off_nadir = math.degrees(
            math.acos(-sum(sight * spacecraft) / (math.hypot(*sight) * math.hypot(*spacecraft)))
        )
        sun_elevation = (earth + place).at(best).observe(sun).apparent().altaz()[0].degrees

        assert each["off_nadir_deg"] == pytest.approx(off_nadir, abs=0.05), each["id"]
        assert off_nadir <= 30.3, each["id"]
        # The almanac's low-precision Sun is good to about 0.01° in direction.
        assert each["sun_elevation_deg"] == pytest.approx(sun_elevation, abs=0.05), each["id"]
        assert sun_elevation >= 10 - 0.05, each["id"]
        assert each["start"] <= each["best_at"] <= each["end"]


def test_longyearbyen_in_the_polar_night_has_none(opportunities):
    answer, _ = opportunities

    assert not [each for each in answer["opportunities"] if each["area_id"] == "longyearbyen"]


def test_opportunities_come_by_best_moment_and_start_after_now(opportunities):
    answer, _ = opportunities
    bests = [datetime.fromisoformat(each["best_at"]) for each in answer["opportunities"]]

    assert bests == sorted(bests)
    assert min(datetime.fromisoformat(each["end"]) for each in answer["opportunities"]) > (
        AN_HOUR_AFTER_EPOCH
    )
    assert max(bests) < AN_HOUR_AFTER_EPOCH + timedelta(days=7)


def test_an_invalid_file_is_listed_with_its_first_problem(tmp_path):
    folder = tmp_path / "targets"
    area_file(folder, "sofia", (TARGETS_DIRECTORY / "sofia.yaml").read_text())
    area_file(folder, "nowhere", "id: nowhere\nname: Nowhere\nlatitude: 91\nlongitude: 0\n")
    area_file(
        folder, "misnamed", "id: elsewhere\nname: X\nlatitude: 0\nlongitude: 0\npriority: 1\n"
    )
    area_file(folder, "broken", "id: [\n")

    areas, problems = load_targets(folder)

    assert [area.id for area in areas] == ["sofia"]
    assert [(problem.file, problem.problem) for problem in problems] == [
        ("broken.yaml", "the YAML can't be read at line 2"),
        ("misnamed.yaml", "its id is elsewhere, but the file is named misnamed"),
        ("nowhere.yaml", "latitude: input should be less than or equal to 90"),
    ]
