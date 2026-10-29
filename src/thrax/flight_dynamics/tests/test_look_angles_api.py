from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.astro.frames import teme_to_earth_fixed
from thrax.astro.look_angles import compass_point, look_angles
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
from thrax.ground_stations.catalogue import load_station_catalogue

AN_HOUR_AFTER_EPOCH = RECORDED_EPOCH + timedelta(hours=1)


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


def test_the_look_angles_are_astros_from_each_station_at_sim_clock_time(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        answer = client.get("/look-angles").json()

    teme = Orbit(RECORDED_ELEMENT_SET).state_at(AN_HOUR_AFTER_EPOCH)
    spacecraft = teme_to_earth_fixed(teme.position_km, AN_HOUR_AFTER_EPOCH)
    stations = load_station_catalogue()
    assert answer["kind"] == "look_angles"
    assert answer["sim_clock_utc"] == "2026-10-28T00:00:01.327680Z"
    assert [seen["station_id"] for seen in answer["stations"]] == [s.id for s in stations]
    for seen, station in zip(answer["stations"], stations, strict=True):
        expected = look_angles(station.position(), spacecraft)
        assert seen["elevation_deg"] == pytest.approx(expected.elevation_deg)
        assert seen["azimuth_deg"] == pytest.approx(expected.azimuth_deg)
        assert seen["azimuth_compass"] == compass_point(expected.azimuth_deg)
        assert seen["range_km"] == pytest.approx(expected.range_km)
        assert seen["above_mask"] == (expected.elevation_deg > station.elevation_mask.degrees)


def test_with_no_element_set_the_look_angles_say_there_is_no_orbit_data(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True

    with flight_dynamics(tmp_path, celestrak, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = client.get("/look-angles").json()

    assert answer["kind"] == "no_orbit_data"
