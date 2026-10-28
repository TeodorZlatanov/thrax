from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.astro.eclipse import shadow
from thrax.astro.footprint import footprint_radius_deg
from thrax.astro.frames import geodetic_position, spherical_position, teme_to_earth_fixed
from thrax.astro.propagation import Orbit
from thrax.astro.sun import subsolar_point, sun_position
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


def test_the_state_is_where_astro_puts_the_stored_element_set_at_sim_clock_time(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        state = client.get("/spacecraft-state").json()

    teme = Orbit(RECORDED_ELEMENT_SET).state_at(AN_HOUR_AFTER_EPOCH)
    expected = geodetic_position(teme_to_earth_fixed(teme.position_km, AN_HOUR_AFTER_EPOCH))
    assert state["kind"] == "spacecraft_state"
    assert state["sim_clock_utc"] == "2026-10-28T00:00:01.327680Z"
    assert state["clock_source"] == "sim"
    assert state["latitude_deg"] == pytest.approx(expected.latitude_deg)
    assert state["longitude_deg"] == pytest.approx(expected.longitude_deg)
    assert state["altitude_km"] == pytest.approx(expected.altitude_km)
    assert state["speed_km_per_s"] == pytest.approx(teme.velocity_km_per_s.magnitude())
    assert state["element_set_epoch"] == "2026-10-27T23:00:01.327680Z"


def test_with_the_sim_clock_unreachable_the_clock_source_is_fallback(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH, answering=False)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        state = client.get("/spacecraft-state").json()

    assert state["clock_source"] == "fallback"


def test_a_newly_stored_epoch_is_used_on_the_next_request(tmp_path):
    newer = element_set_with_epoch(RECORDED_EPOCH + timedelta(hours=3))
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET, newer)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass

    clock.advance(timedelta(hours=2))
    with flight_dynamics(tmp_path, celestrak, clock) as client:
        state = client.get("/spacecraft-state").json()

    assert state["element_set_epoch"] == "2026-10-28T02:00:01.327680Z"


def test_with_no_element_set_the_state_says_there_is_no_orbit_data(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True

    with flight_dynamics(tmp_path, celestrak, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        state = client.get("/spacecraft-state").json()

    assert state["kind"] == "no_orbit_data"
    assert state["next_fetch_at"] == "2026-10-28T02:00:01.327680Z"


def test_the_state_says_where_the_sun_is_overhead_at_sim_clock_time(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        state = client.get("/spacecraft-state").json()

    sun = subsolar_point(AN_HOUR_AFTER_EPOCH)
    assert state["subsolar_latitude_deg"] == pytest.approx(sun.latitude_deg)
    assert state["subsolar_longitude_deg"] == pytest.approx(sun.longitude_deg)


def test_with_no_element_set_the_answer_still_says_where_the_sun_is(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True

    with flight_dynamics(tmp_path, celestrak, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        state = client.get("/spacecraft-state").json()

    sun = subsolar_point(AN_HOUR_AFTER_EPOCH)
    assert state["kind"] == "no_orbit_data"
    assert state["sim_clock_utc"] == "2026-10-28T00:00:01.327680Z"
    assert state["subsolar_latitude_deg"] == pytest.approx(sun.latitude_deg)
    assert state["subsolar_longitude_deg"] == pytest.approx(sun.longitude_deg)


def test_the_state_carries_the_footprint_radius_for_the_altitude_above_the_sphere(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        state = client.get("/spacecraft-state").json()

    teme = Orbit(RECORDED_ELEMENT_SET).state_at(AN_HOUR_AFTER_EPOCH)
    above_sphere = spherical_position(teme_to_earth_fixed(teme.position_km, AN_HOUR_AFTER_EPOCH))
    assert state["footprint_radius_deg"] == pytest.approx(
        footprint_radius_deg(altitude_km=above_sphere.altitude_km)
    )
    assert 21 < state["footprint_radius_deg"] < 23


@pytest.mark.parametrize("offset_s", [0, 1800, 3600])
def test_the_state_says_whether_the_spacecraft_is_sunlit_at_its_own_time(tmp_path, offset_s):
    clock = FakeSimClock(RECORDED_EPOCH + timedelta(hours=1))
    at = clock.utc + timedelta(seconds=offset_s)
    expected = not shadow(
        Orbit(RECORDED_ELEMENT_SET).state_at(at).position_km, sun_position(at)
    ).in_eclipse

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        state = client.get("/spacecraft-state", params={"offset_s": offset_s}).json()

    assert state["sunlit"] is expected


def test_over_an_orbit_the_state_is_sunlit_and_in_eclipse_by_turns(tmp_path):
    clock = FakeSimClock(RECORDED_EPOCH + timedelta(hours=1))

    with flight_dynamics(tmp_path, FakeCelesTrak(RECORDED_ELEMENT_SET), clock) as client:
        answers = {
            client.get("/spacecraft-state", params={"offset_s": minutes * 60}).json()["sunlit"]
            for minutes in range(0, 95, 5)
        }

    assert answers == {True, False}
