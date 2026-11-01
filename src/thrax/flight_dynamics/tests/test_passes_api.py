import threading
import time
from datetime import datetime, timedelta
from itertools import pairwise

import pytest
import yaml
from fastapi.testclient import TestClient

from thrax.astro.ground_track import ground_track
from thrax.astro.passes import PassStation, find_passes
from thrax.astro.propagation import Orbit
from thrax.flight_dynamics.app import create_app
from thrax.flight_dynamics.tests.fakes import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    FakeCelesTrak,
    FakeSimClock,
    element_set_with_epoch,
)
from thrax.ground_stations.catalogue import STATION_CATALOGUE_FILE, load_station_catalogue

AN_HOUR_AFTER_EPOCH = RECORDED_EPOCH + timedelta(hours=1)
DAY = timedelta(hours=24)


def flight_dynamics(store, clock, celestrak=None, **options):
    app = create_app(
        celestrak=celestrak or FakeCelesTrak(RECORDED_ELEMENT_SET),
        store_folder=store,
        sim_clock=clock,
        **options,
    )
    return TestClient(app)


def answer_when_ready(client, path: str, kind: str, *, epoch: str | None = None) -> dict:
    """Ask `path` until the background prediction (from `epoch`, if given) is in."""
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        answer = client.get(path).json()
        if answer["kind"] == kind and epoch in (None, answer["element_set_epoch"]):
            return answer
        time.sleep(0.05)
    raise AssertionError(f"no prediction in 20 s; last answer {answer}")


def passes_when_ready(client, *, epoch: str | None = None) -> dict:
    """Ask for the passes until the background prediction (from `epoch`, if given) is in."""
    return answer_when_ready(client, "/passes", "passes", epoch=epoch)


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text)


def test_the_list_holds_the_passes_ending_after_now_and_starting_within_24_hours(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = passes_when_ready(client)

    listed = answer["passes"]
    assert answer["sim_clock_utc"] == "2026-10-28T00:00:01.327680Z"
    assert answer["element_set_epoch"] == "2026-10-27T23:00:01.327680Z"
    assert {each["station_id"] for each in listed} == {
        "plana", "svalbard", "punta-arenas", "hartebeesthoek", "dubbo", "satnogs-4111",
    }  # fmt: skip
    assert [each["aos"] for each in listed] == sorted(each["aos"] for each in listed)
    for each in listed:
        assert utc(each["los"]) > AN_HOUR_AFTER_EPOCH
        assert utc(each["aos"]) <= AN_HOUR_AFTER_EPOCH + DAY
        assert each["duration_s"] == pytest.approx(
            (utc(each["los"]) - utc(each["aos"])).total_seconds()
        )
        assert each["id"].startswith(each["station_id"] + "-")


def test_each_pass_is_the_one_astro_finds(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = passes_when_ready(client)

    plana = next(station for station in load_station_catalogue() if station.id == "plana")
    (expected,) = find_passes(
        Orbit(RECORDED_ELEMENT_SET),
        [PassStation(plana.position(), plana.elevation_mask.degrees)],
        start=AN_HOUR_AFTER_EPOCH,
        end=AN_HOUR_AFTER_EPOCH + DAY,
    )
    first = next(each for each in answer["passes"] if each["station_id"] == "plana")
    assert abs((utc(first["aos"]) - expected[0].aos).total_seconds()) < 0.2
    assert first["max_elevation_deg"] == pytest.approx(expected[0].max_elevation_deg, abs=1e-3)
    assert first["aos_compass"] == "E"
    assert first["los_compass"] == "NE"


def test_a_pass_in_progress_is_listed_and_the_look_angles_agree(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        first = passes_when_ready(client)["passes"][0]
    middle = utc(first["aos"]) + (utc(first["los"]) - utc(first["aos"])) / 2

    with flight_dynamics(tmp_path, FakeSimClock(middle)) as client:
        listed = passes_when_ready(client)["passes"]
        seen = client.get("/look-angles").json()["stations"]

    assert listed[0]["station_id"] == first["station_id"]
    assert abs((utc(listed[0]["aos"]) - utc(first["aos"])).total_seconds()) < 0.2
    above = {each["station_id"] for each in seen if each["above_mask"]}
    assert first["station_id"] in above


def test_each_station_has_its_first_pass_after_the_24_hours(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = passes_when_ready(client)

    list_end = AN_HOUR_AFTER_EPOCH + DAY
    for station in answer["after_24_hours"]:
        later = station["next_pass"]
        assert later is not None
        assert later["station_id"] == station["station_id"]
        assert utc(later["aos"]) > list_end
        assert utc(later["aos"]) < list_end + timedelta(hours=12)


def test_a_pass_leaves_the_list_once_the_sim_clock_is_past_its_los(tmp_path):
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)
    with flight_dynamics(tmp_path, clock) as client:
        first = passes_when_ready(client)["passes"][0]
        clock.utc = utc(first["los"]) + timedelta(seconds=1)
        after = client.get("/passes").json()["passes"]

    assert first["id"] not in [each["id"] for each in after]


def test_before_the_first_prediction_finishes_the_answer_is_computing(tmp_path):
    release = threading.Event()

    def slow_finder(*arguments, **options):
        release.wait(10)
        return find_passes(*arguments, **options)

    with flight_dynamics(
        tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH), pass_finder=slow_finder
    ) as client:
        computing = client.get("/passes").json()
        release.set()
        ready = passes_when_ready(client)

    assert computing == {"kind": "computing", "sim_clock_utc": "2026-10-28T00:00:01.327680Z"}
    assert ready["passes"]


def test_with_no_element_set_the_passes_say_there_is_no_orbit_data(tmp_path):
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET)
    celestrak.failing = True

    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH), celestrak) as client:
        answer = client.get("/passes").json()

    assert answer["kind"] == "no_orbit_data"


def test_a_new_element_set_leads_to_new_passes(tmp_path):
    newer = element_set_with_epoch(RECORDED_EPOCH + timedelta(hours=3))
    celestrak = FakeCelesTrak(RECORDED_ELEMENT_SET, newer)
    clock = FakeSimClock(AN_HOUR_AFTER_EPOCH)

    with flight_dynamics(
        tmp_path, clock, celestrak, check_every=timedelta(milliseconds=50)
    ) as client:
        passes_when_ready(client, epoch="2026-10-27T23:00:01.327680Z")
        clock.advance(timedelta(hours=2))
        answer = passes_when_ready(client, epoch="2026-10-28T02:00:01.327680Z")

    assert answer["passes"]


def test_one_pass_comes_with_its_ground_track_from_aos_to_los_every_10_s(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        listed = passes_when_ready(client)["passes"][0]
        detail = client.get(f"/passes/{listed['id']}").json()

    track = [utc(point["utc"]) for point in detail["ground_track"]]
    assert detail["kind"] == "pass"
    assert {key: detail[key] for key in listed} == listed
    assert track[0] == utc(listed["aos"])
    assert track[-1] == utc(listed["los"])
    assert all(later - earlier <= timedelta(seconds=10) for earlier, later in pairwise(track))
    expected = ground_track(Orbit(RECORDED_ELEMENT_SET), [track[1]])[0]
    assert detail["ground_track"][1]["latitude_deg"] == pytest.approx(expected.latitude_deg)
    assert detail["ground_track"][1]["longitude_deg"] == pytest.approx(expected.longitude_deg)


def test_one_pass_comes_with_its_sky_path_from_mask_at_aos_to_mask_at_los(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        listed = passes_when_ready(client)["passes"][0]
        detail = client.get(f"/passes/{listed['id']}").json()

    sky_path = detail["sky_path"]
    mask = next(
        station.elevation_mask.degrees
        for station in load_station_catalogue()
        if station.id == listed["station_id"]
    )
    assert [point["utc"] for point in sky_path] == [
        point["utc"] for point in detail["ground_track"]
    ]
    assert utc(sky_path[0]["utc"]) == utc(listed["aos"])
    assert utc(sky_path[-1]["utc"]) == utc(listed["los"])
    assert sky_path[0]["elevation_deg"] == pytest.approx(mask, abs=0.05)
    assert sky_path[-1]["elevation_deg"] == pytest.approx(mask, abs=0.05)
    assert sky_path[0]["azimuth_deg"] == pytest.approx(listed["aos_azimuth_deg"], abs=0.01)
    highest = max(point["elevation_deg"] for point in sky_path)
    assert highest == pytest.approx(listed["max_elevation_deg"], abs=0.5)
    assert highest <= listed["max_elevation_deg"] + 1e-6


def test_the_sky_path_matches_the_look_angles_at_the_same_time(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        listed = passes_when_ready(client)["passes"][0]
        point = client.get(f"/passes/{listed['id']}").json()["sky_path"][5]

    with flight_dynamics(tmp_path, FakeSimClock(utc(point["utc"]))) as client:
        seen = client.get("/look-angles").json()["stations"]

    from_station = next(each for each in seen if each["station_id"] == listed["station_id"])
    assert point["azimuth_deg"] == pytest.approx(from_station["azimuth_deg"])
    assert point["elevation_deg"] == pytest.approx(from_station["elevation_deg"])


def test_an_unknown_pass_answers_404(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        passes_when_ready(client)
        answer = client.get("/passes/plana-20990101T000000Z")

    assert answer.status_code == 404


def test_a_pass_carries_no_maintenance_when_its_station_plans_none(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = passes_when_ready(client)
        detail = client.get(f"/passes/{answer['passes'][0]['id']}").json()

    assert all(each["maintenance"] is None for each in answer["passes"])
    assert all(each["next_pass"]["maintenance"] is None for each in answer["after_24_hours"])
    assert detail["maintenance"] is None


def plana_with_windows(tmp_path, *windows: dict):
    catalogue = yaml.safe_load(STATION_CATALOGUE_FILE.read_text())
    plana = next(station for station in catalogue["stations"] if station["id"] == "plana")
    plana["maintenance_windows"] = list(windows)
    path = tmp_path / "stations.yaml"
    path.write_text(yaml.safe_dump(catalogue))
    return path


def test_a_pass_overlapping_a_window_at_all_carries_the_first_one_it_overlaps(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        before = passes_when_ready(client)
    first, second = [each for each in before["passes"] if each["station_id"] == "plana"][:2]
    later = next(e for e in before["after_24_hours"] if e["station_id"] == "plana")["next_pass"]
    # Overlaps the first pass by its last second, ends exactly at the second's AOS, and covers
    # the pass after the 24 hours.
    tail = {"start": utc(first["los"]) - timedelta(seconds=1), "reason": "Antenna service"}
    tail["end"] = utc(second["aos"])
    covering = {
        "start": utc(later["aos"]) - timedelta(minutes=5),
        "end": utc(later["los"]) + timedelta(minutes=5),
        "reason": "Rotator check",
    }
    catalogue = plana_with_windows(tmp_path, covering, tail)

    with flight_dynamics(
        tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH), station_catalogue=catalogue
    ) as client:
        answer = passes_when_ready(client)
        detail = client.get(f"/passes/{first['id']}").json()

    by_id = {each["id"]: each for each in answer["passes"]}
    expected_tail = {
        "start": tail["start"].isoformat().replace("+00:00", "Z"),
        "end": tail["end"].isoformat().replace("+00:00", "Z"),
        "reason": "Antenna service",
    }
    assert by_id[first["id"]]["maintenance"] == expected_tail
    assert detail["maintenance"] == expected_tail
    assert by_id[second["id"]]["maintenance"] is None
    plana_later = next(e for e in answer["after_24_hours"] if e["station_id"] == "plana")
    assert plana_later["next_pass"]["maintenance"]["reason"] == "Rotator check"
    others = [each for each in answer["passes"] if each["station_id"] != "plana"]
    assert all(each["maintenance"] is None for each in others)


def test_a_pass_at_a_station_that_receives_s_band_is_an_s_band_pass(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = passes_when_ready(client)

    sband = {each["station_id"]: each["sband"] for each in answer["passes"]}
    assert sband.get("plana", True) is True
    assert sband.get("dubbo", False) is False
    assert set(sband.values()) == {True, False}
