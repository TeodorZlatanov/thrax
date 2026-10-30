import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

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
TWO_HOURS = timedelta(hours=2)


def flight_dynamics(store, celestrak, clock, **options):
    return TestClient(
        create_app(
            celestrak=celestrak,
            store_folder=store,
            sim_clock=clock,
            pass_finder=no_passes,
            eclipse_finder=no_eclipses,
            **options,
        )
    )


def stored_files(store):
    return sorted(path.name for path in store.glob("69024-*.json"))


def test_first_start_fetches_once_and_serves_the_element_set(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)

    with flight_dynamics(tmp_path, celestrak, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        current = client.get("/element-set").json()

    assert celestrak.requests == 1
    assert current["kind"] == "element_set"
    assert current["source"] == "CelesTrak"
    assert current["catalogue_number"] == 69024
    assert current["epoch"] == "2026-10-27T23:00:01.327680Z"
    assert current["age_hours"] == 1.0
    assert current["staleness"] == "nominal"
    assert current["last_attempt"]["outcome"] == "success"
    assert current["next_fetch_at"] == "2026-10-28T02:00:01.327680Z"


def test_a_restart_within_2_hours_does_not_fetch_again(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass

    clock.advance(timedelta(hours=1, minutes=59))
    with flight_dynamics(tmp_path, celestrak, clock) as client:
        assert client.get("/element-set").json()["kind"] == "element_set"

    assert celestrak.requests == 1


def test_a_restart_after_2_hours_fetches_again(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass

    clock.advance(TWO_HOURS)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass

    assert celestrak.requests == 2


def test_the_background_check_fetches_again_once_2_hours_have_passed(tmp_path):
    newer = element_set_with_epoch(RECORDED_EPOCH + timedelta(hours=3))
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET, newer)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, celestrak, clock, check_every=timedelta(seconds=0.01)) as client:
        time.sleep(0.1)
        assert celestrak.requests == 1

        clock.advance(TWO_HOURS)
        deadline = time.monotonic() + 2
        while celestrak.requests < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        current = client.get("/element-set").json()
        state = client.get("/spacecraft-state").json()

    assert celestrak.requests == 2
    assert current["epoch"] == "2026-10-28T02:00:01.327680Z"
    assert state["element_set_epoch"] == "2026-10-28T02:00:01.327680Z"


def test_a_new_epoch_is_stored_as_its_own_file_and_the_same_epoch_is_not(tmp_path):
    newer = element_set_with_epoch(RECORDED_EPOCH + timedelta(hours=3))
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET, RECORDED_ELEMENT_SET, newer)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(tmp_path, celestrak, clock):
        pass
    first = (tmp_path / stored_files(tmp_path)[0]).read_text()
    clock.advance(TWO_HOURS)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass
    assert len(stored_files(tmp_path)) == 1

    clock.advance(TWO_HOURS)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass

    assert stored_files(tmp_path) == [
        "69024-2026-10-27T23-00-01.327680Z.json",
        "69024-2026-10-28T02-00-01.327680Z.json",
    ]
    assert (tmp_path / stored_files(tmp_path)[0]).read_text() == first


def test_with_celestrak_failing_it_still_tries_once_per_window_and_serves_the_cached_set(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    with flight_dynamics(tmp_path, celestrak, clock):
        pass

    celestrak.failing = True
    clock.advance(TWO_HOURS)
    for _ in range(3):
        with flight_dynamics(tmp_path, celestrak, clock) as client:
            current = client.get("/element-set").json()
        clock.advance(timedelta(minutes=30))

    assert celestrak.requests == 2
    assert current["kind"] == "element_set"
    assert current["epoch"] == "2026-10-27T23:00:01.327680Z"
    assert current["last_attempt"] == {
        "at": "2026-10-28T02:00:01.327680Z",
        "outcome": "failure",
        "message": "HTTP 503 Service Unavailable",
    }
    assert current["next_fetch_at"] == "2026-10-28T04:00:01.327680Z"


def test_with_no_element_set_and_celestrak_failing_it_reports_when_it_will_retry(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True

    with flight_dynamics(tmp_path, celestrak, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        current = client.get("/element-set").json()

    assert current == {
        "kind": "no_orbit_data",
        "last_attempt": {
            "at": "2026-10-28T00:00:01.327680Z",
            "outcome": "failure",
            "message": "HTTP 503 Service Unavailable",
        },
        "next_fetch_at": "2026-10-28T02:00:01.327680Z",
    }


def test_staleness_turns_to_warning_just_after_3_days_and_alarm_just_after_7(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    levels = {}

    with flight_dynamics(tmp_path, celestrak, clock) as client:
        for age in [
            timedelta(days=3),
            timedelta(days=3, seconds=1),
            timedelta(days=7),
            timedelta(days=7, seconds=1),
        ]:
            clock.utc = RECORDED_EPOCH + age
            levels[age] = client.get("/element-set").json()["staleness"]

    assert list(levels.values()) == ["nominal", "warning", "warning", "alarm"]


def test_when_the_store_cant_be_written_it_still_tries_only_once_per_window(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    tmp_path.chmod(0o500)
    try:
        with flight_dynamics(
            tmp_path, celestrak, clock, check_every=timedelta(seconds=0.01)
        ) as client:
            time.sleep(0.2)
            current = client.get("/element-set").json()
    finally:
        tmp_path.chmod(0o700)

    assert celestrak.requests == 1
    assert current["kind"] == "no_orbit_data"
    assert current["last_attempt"]["outcome"] == "failure"
    assert current["next_fetch_at"] == "2026-10-28T02:00:01.327680Z"


def test_the_element_set_gives_its_mean_orbit_for_the_orbit_card(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)

    with flight_dynamics(tmp_path, celestrak, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        current = client.get("/element-set").json()

    # The recorded element set's mean motion is 15.21270222 rev/day: 1440 / 15.2127 min a turn,
    # and Kepler's third law gives a = 6,880.1 km, 502.0 km above the equator.
    assert current["period_min"] == pytest.approx(94.658, abs=0.001)
    assert current["mean_altitude_km"] == pytest.approx(502.0, abs=0.1)
    assert current["inclination_deg"] == 97.3903
    assert current["eccentricity"] == 0.00013417
    assert current["raan_deg"] == 196.339
