"""What the 3D view is drawn from, through the HTTP API."""

import json
import math
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from thrax.astro.eclipse import find_eclipses
from thrax.astro.propagation import Orbit
from thrax.flight_dynamics.app import create_app
from thrax.flight_dynamics.tests.fakes import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    FakeCelesTrak,
    FakeSimClock,
    no_eclipses,
    no_passes,
)
from thrax.pointing.law import ARRAYS_AXIS, IMAGER_AXIS
from thrax.pointing.rotation import angle_between, dot, scale, to_inertial, unit
from thrax.spacecraft_model.figures import MODEL_FILES

NOW = RECORDED_EPOCH + timedelta(hours=1)
SETTLED = json.loads(
    (Path(__file__).parents[2] / "pointing/tests/data/settled-attitudes.json").read_text()
)
"""Where the Simulator's catch-up settles at one moment; a Simulator test holds it to them."""


def flight_dynamics(store, clock, **how) -> TestClient:
    return TestClient(
        create_app(
            celestrak=FakeCelesTrak(RECORDED_ELEMENT_SET),
            store_folder=store,
            sim_clock=clock,
            pass_finder=no_passes,
            eclipse_finder=no_eclipses,
            **how,
        )
    )


def picture(store, at: datetime = NOW, asked: dict | None = None) -> dict:
    with flight_dynamics(store, FakeSimClock(at)) as client:
        answer = client.get("/picture", params=asked)
    assert answer.status_code == 200
    return answer.json()


def off_deg(quaternion, body_axis, direction) -> float:
    return math.degrees(angle_between(to_inertial(tuple(quaternion), body_axis), direction))


def test_each_attitude_turns_the_axis_its_mode_points_onto_what_it_points_at(tmp_path):
    first = picture(tmp_path)["moments"][0]
    sun, down = tuple(first["sun_direction"]), scale(unit(tuple(first["position_km"])), -1)
    attitudes = first["attitudes"]

    assert off_deg(attitudes["sun"], ARRAYS_AXIS, sun) == pytest.approx(0, abs=1e-6)
    assert off_deg(attitudes["nadir"], IMAGER_AXIS, down) == pytest.approx(0, abs=1e-6)
    assert off_deg(attitudes["nadir_along_track"], IMAGER_AXIS, down) == pytest.approx(0, abs=1e-6)
    along = to_inertial(tuple(attitudes["nadir_along_track"]), (1.0, 0.0, 0.0))
    # A thousandth of a radian: the orbit isn't quite a circle, so its travel isn't quite level.
    assert abs(dot(along, unit(tuple(first["velocity_km_per_s"])))) == pytest.approx(1, abs=1e-5)
    assert attitudes["target"] is None


def test_the_attitudes_are_where_the_simulator_settles(tmp_path):
    place = SETTLED["place"]

    first = picture(tmp_path, datetime.fromisoformat(SETTLED["utc"]), place)["moments"][0]

    for mode, quaternion in SETTLED["attitudes"].items():
        assert first["attitudes"][mode] == pytest.approx(quaternion, abs=1e-6), mode


def test_the_position_is_the_one_s1_shows(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(NOW)) as client:
        first = client.get("/picture").json()["moments"][0]
        state = client.get("/spacecraft-state").json()

    assert first["latitude_deg"] == pytest.approx(state["latitude_deg"])
    assert first["longitude_deg"] == pytest.approx(state["longitude_deg"])
    assert first["in_eclipse"] is not state["sunlit"]
    assert math.hypot(*first["velocity_km_per_s"]) == pytest.approx(state["speed_km_per_s"])


def test_the_stretch_goes_into_eclipse_when_the_eclipse_list_says(tmp_path):
    found = find_eclipses(Orbit(RECORDED_ELEMENT_SET), start=NOW, end=NOW + timedelta(hours=3))
    eclipse = next(each for each in found if not each.cut_at_start)
    start = eclipse.entry - timedelta(seconds=30)

    moments = picture(tmp_path, start)["moments"]

    dark = [moment["in_eclipse"] for moment in moments]
    assert dark == [index * 5 > 30 for index in range(13)]


@pytest.mark.parametrize(
    ("ahead_s", "step_s", "count"), [(1, 5, 2), (60, 5, 13), (600, 5, 121), (3600, 30, 121)]
)
def test_a_longer_stretch_takes_longer_steps(tmp_path, ahead_s, step_s, count):
    answer = picture(tmp_path, asked={"ahead_s": ahead_s})

    times = [datetime.fromisoformat(moment["utc"]) for moment in answer["moments"]]
    assert answer["step_s"] == step_s
    assert len(times) == count
    assert times[0] == NOW
    assert times[-1] - NOW >= timedelta(seconds=ahead_s)


def test_a_place_is_aimed_at_only_while_it_is_above_the_horizon(tmp_path):
    under = picture(tmp_path)["moments"][0]
    here = {"latitude_deg": under["latitude_deg"], "longitude_deg": under["longitude_deg"]}
    far = {"latitude_deg": -under["latitude_deg"], "longitude_deg": 0.0}

    aimed = picture(tmp_path, asked=here)["moments"][0]
    down = scale(unit(tuple(aimed["position_km"])), -1)

    # Straight down to the ellipsoid leans up to 0.2° from the Earth's centre.
    assert off_deg(aimed["attitudes"]["target"], IMAGER_AXIS, down) < 0.25
    assert picture(tmp_path, asked=far)["moments"][0]["attitudes"]["target"] is None


def test_an_answer_says_which_place_it_is_for(tmp_path):
    sofia = {"latitude_deg": 42.7, "longitude_deg": 23.32}

    assert picture(tmp_path, asked=sofia)["place"] == sofia
    assert picture(tmp_path)["place"] is None


@pytest.mark.parametrize(
    "asked",
    [
        {"ahead_s": 0},
        {"ahead_s": 3601},
        {"latitude_deg": 91, "longitude_deg": 0},
        {"latitude_deg": 0, "longitude_deg": -181},
        {"latitude_deg": 42.7},
    ],
)
def test_a_bad_stretch_or_place_is_refused(tmp_path, asked):
    with flight_dynamics(tmp_path, FakeSimClock(NOW)) as client:
        assert client.get("/picture", params=asked).status_code == 422


@pytest.mark.parametrize("model", MODEL_FILES)
def test_the_shape_is_the_models_own(tmp_path, model):
    with flight_dynamics(tmp_path, FakeSimClock(NOW), model=model, has_imager=False) as client:
        shape = client.get("/picture").json()["shape"]

    assert (shape["model"], shape["has_imager"]) == (model, False)
    # Each wing is as long as the body, and the generation is two wings' worth of cells.
    assert shape["wing_length_mm"] == shape["size_mm"][2]
    assert shape["solar_generation_w"] > 25


def test_without_an_element_set_there_are_the_shape_the_sun_and_the_next_try(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True
    app = create_app(
        celestrak=celestrak,
        store_folder=tmp_path,
        sim_clock=FakeSimClock(NOW),
        pass_finder=no_passes,
        eclipse_finder=no_eclipses,
    )
    with TestClient(app) as client:
        answer = client.get("/picture").json()

    assert answer["kind"] == "no_orbit_data"
    assert math.hypot(*answer["sun_direction"]) == pytest.approx(1)
    assert answer["shape"]["model"] == "6U"
    assert datetime.fromisoformat(answer["next_fetch_at"]) > NOW
