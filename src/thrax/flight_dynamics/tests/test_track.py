import itertools
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.astro.eclipse import shadow
from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.flight_dynamics.app import create_app
from thrax.flight_dynamics.tests.fakes import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    FakeCelesTrak,
    FakeSimClock,
    element_set_with_epoch,
    no_eclipses,
    no_passes,
)

AN_HOUR_AFTER_EPOCH = RECORDED_EPOCH + timedelta(hours=1)
PERIOD = Orbit(RECORDED_ELEMENT_SET).period()


def flight_dynamics(store, celestrak, clock):
    return TestClient(
        create_app(
            celestrak=celestrak,
            store_folder=store,
            sim_clock=clock,
            pass_finder=no_passes,
            eclipse_finder=no_eclipses,
        )
    )


def times_of(track: dict) -> list[datetime]:
    return [datetime.fromisoformat(point["utc"]) for point in track["ground_track"]]


def test_the_track_runs_from_one_orbit_before_to_one_after_every_30_s(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        track = client.get("/track").json()

    times = times_of(track)
    assert track["kind"] == "track"
    assert track["step_s"] == 30
    assert times == sorted(times)
    assert {later - earlier for earlier, later in itertools.pairwise(times)} == {
        timedelta(seconds=30)
    }
    assert AN_HOUR_AFTER_EPOCH - PERIOD <= times[0] < AN_HOUR_AFTER_EPOCH - PERIOD + timedelta(30)
    assert AN_HOUR_AFTER_EPOCH + PERIOD - timedelta(30) < times[-1] <= AN_HOUR_AFTER_EPOCH + PERIOD


def test_the_track_passes_through_the_state_at_the_requested_time(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        track = client.get("/track").json()
        state = client.get("/spacecraft-state").json()

    now = next(p for p in track["ground_track"] if p["utc"] == state["sim_clock_utc"])
    assert track["computed_for_utc"] == state["sim_clock_utc"]
    assert now["latitude_deg"] == pytest.approx(state["latitude_deg"])
    assert now["longitude_deg"] == pytest.approx(state["longitude_deg"])
    assert track["orbit_path"][0]["latitude_deg"] == pytest.approx(state["latitude_deg"])
    assert track["orbit_path"][0]["altitude_km"] == pytest.approx(state["altitude_km"])


def test_the_orbit_path_is_one_orbit_at_30_s_steps(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        path = client.get("/track").json()["orbit_path"]

    assert len(path) == int(PERIOD / timedelta(seconds=30)) + 2
    assert all(450 < point["altitude_km"] < 550 for point in path)


def test_with_no_element_set_the_track_says_there_is_no_orbit_data(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True

    with flight_dynamics(tmp_path, celestrak, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        track = client.get("/track").json()

    assert track["kind"] == "no_orbit_data"


def test_a_newly_stored_epoch_is_used_by_the_next_track(tmp_path):
    newer = element_set_with_epoch(RECORDED_EPOCH + timedelta(hours=3))
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET, newer)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass

    clock.advance(timedelta(hours=2))
    with flight_dynamics(tmp_path, celestrak, clock) as client:
        track = client.get("/track").json()

    assert track["element_set_epoch"] == "2026-10-28T02:00:01.327680Z"


def test_the_track_carries_the_eclipses_over_its_span(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        track = client.get("/track").json()

    times = times_of(track)
    eclipses = [
        (datetime.fromisoformat(each["entry"]), datetime.fromisoformat(each["exit"]))
        for each in track["eclipses"]
    ]
    # Two orbits of about 95 minutes, with an eclipse of about 35 minutes in each.
    assert len(eclipses) in (2, 3)
    for entry, leave in eclipses:
        assert times[0] <= entry < leave <= times[-1]
    orbit = Orbit(RECORDED_ELEMENT_SET)
    entry, leave = eclipses[1]
    middle = entry + (leave - entry) / 2
    assert shadow(orbit.state_at(middle).position_km, sun_position(middle)).in_eclipse
    assert not shadow(
        orbit.state_at(leave + timedelta(seconds=1)).position_km,
        sun_position(leave + timedelta(seconds=1)),
    ).in_eclipse


def test_a_previewed_track_carries_the_eclipses_of_its_own_time(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        track = client.get("/track", params={"offset_s": 6 * 3600}).json()

    first_entry = datetime.fromisoformat(track["eclipses"][0]["entry"])
    assert first_entry >= AN_HOUR_AFTER_EPOCH + timedelta(hours=6) - PERIOD
