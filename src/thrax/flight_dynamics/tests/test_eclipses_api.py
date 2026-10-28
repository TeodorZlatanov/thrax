import threading
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.astro.eclipse import Eclipse, find_eclipses
from thrax.astro.propagation import Orbit
from thrax.flight_dynamics.app import create_app
from thrax.flight_dynamics.tests.fakes import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    FakeCelesTrak,
    FakeSimClock,
    element_set_with_epoch,
    no_passes,
)
from thrax.flight_dynamics.tests.test_passes_api import answer_when_ready

AN_HOUR_AFTER_EPOCH = RECORDED_EPOCH + timedelta(hours=1)
DAY = timedelta(hours=24)


def flight_dynamics(store, clock, celestrak=None, **options):
    app = create_app(
        celestrak=celestrak or FakeCelesTrak(RECORDED_ELEMENT_SET),
        store_folder=store,
        sim_clock=clock,
        pass_finder=no_passes,
        **options,
    )
    return TestClient(app)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text)


def test_the_list_holds_the_eclipses_ending_after_now_and_starting_within_24_hours(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = answer_when_ready(client, "/eclipses", "eclipses")

    listed = answer["eclipses"]
    assert answer["element_set_epoch"] == "2026-10-27T23:00:01.327680Z"
    assert len(listed) == 16
    assert [each["entry"] for each in listed] == sorted(each["entry"] for each in listed)
    for each in listed:
        assert utc(each["exit"]) > AN_HOUR_AFTER_EPOCH
        assert utc(each["entry"]) <= AN_HOUR_AFTER_EPOCH + DAY
        assert each["duration_s"] == pytest.approx(
            (utc(each["exit"]) - utc(each["entry"])).total_seconds()
        )


def test_an_eclipse_under_way_has_its_real_entry_as_astro_finds_it(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = answer_when_ready(client, "/eclipses", "eclipses")

    (under_way,) = (
        each
        for each in find_eclipses(
            Orbit(RECORDED_ELEMENT_SET),
            start=AN_HOUR_AFTER_EPOCH - timedelta(hours=1),
            end=AN_HOUR_AFTER_EPOCH + timedelta(minutes=1),
        )
        if each.entry < AN_HOUR_AFTER_EPOCH < each.exit
    )
    first = answer["eclipses"][0]
    assert abs((utc(first["entry"]) - under_way.entry).total_seconds()) < 0.2
    assert abs((utc(first["exit"]) - under_way.exit).total_seconds()) < 0.2


def fixed_eclipses(*eclipses: tuple[datetime, datetime]):
    def finder(orbit, **window) -> list[Eclipse]:
        return [
            Eclipse(entry, leave, cut_at_start=False, cut_at_end=False) for entry, leave in eclipses
        ]

    return finder


def test_an_eclipse_under_way_at_the_sim_clock_time_is_listed(tmp_path):
    now = AN_HOUR_AFTER_EPOCH
    finder = fixed_eclipses(
        (now - timedelta(minutes=40), now - timedelta(minutes=5)),
        (now - timedelta(minutes=10), now + timedelta(minutes=25)),
        (now + DAY + timedelta(minutes=1), now + DAY + timedelta(minutes=36)),
    )
    with flight_dynamics(tmp_path, FakeSimClock(now), eclipse_finder=finder) as client:
        answer = answer_when_ready(client, "/eclipses", "eclipses")

    assert [utc(each["entry"]) for each in answer["eclipses"]] == [now - timedelta(minutes=10)]


def test_cut_eclipses_are_left_out(tmp_path):
    now = AN_HOUR_AFTER_EPOCH

    def finder(orbit, *, start, end) -> list[Eclipse]:
        return [
            Eclipse(start, now + timedelta(minutes=5), cut_at_start=True, cut_at_end=False),
            Eclipse(end - timedelta(minutes=5), end, cut_at_start=False, cut_at_end=True),
        ]

    with flight_dynamics(tmp_path, FakeSimClock(now), eclipse_finder=finder) as client:
        answer = answer_when_ready(client, "/eclipses", "eclipses")

    assert answer["eclipses"] == []


def test_before_the_first_prediction_finishes_the_answer_is_computing(tmp_path):
    release = threading.Event()

    def slow_finder(*arguments, **options):
        release.wait(10)
        return find_eclipses(*arguments, **options)

    with flight_dynamics(
        tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH), eclipse_finder=slow_finder
    ) as client:
        computing = client.get("/eclipses").json()
        release.set()
        ready = answer_when_ready(client, "/eclipses", "eclipses")

    assert computing == {"kind": "computing", "sim_clock_utc": "2026-10-28T00:00:01.327680Z"}
    assert ready["eclipses"]


def test_with_no_element_set_the_eclipses_say_there_is_no_orbit_data(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True

    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH), celestrak) as client:
        answer = client.get("/eclipses").json()

    assert answer["kind"] == "no_orbit_data"


def test_a_new_element_set_leads_to_new_eclipses(tmp_path):
    newer = element_set_with_epoch(RECORDED_EPOCH + timedelta(hours=3))
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET, newer)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(
        tmp_path, clock, celestrak, check_every=timedelta(milliseconds=50)
    ) as client:
        answer_when_ready(client, "/eclipses", "eclipses", epoch="2026-10-27T23:00:01.327680Z")
        clock.advance(timedelta(hours=2))
        answer = answer_when_ready(
            client, "/eclipses", "eclipses", epoch="2026-10-28T02:00:01.327680Z"
        )

    assert answer["eclipses"]
