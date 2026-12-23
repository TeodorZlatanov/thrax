"""Adding and retiring a spacecraft, and the Station conflicts between those flying."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thrax.astro.passes import Pass
from thrax.fleet.registry import BALKAN_1, BALKAN_2, MOST_EVER, FleetFile, FleetSpacecraft
from thrax.flight_dynamics.celestrak import CelesTrakUnavailable, NoSuchObject
from thrax.flight_dynamics.fleet import add_fleet_routes
from thrax.flight_dynamics.predictions import StationPass, pass_id
from thrax.flight_dynamics.station_conflicts import (
    SpacecraftPass,
    next_pass_after,
    station_conflicts,
)
from thrax.flight_dynamics.tests.fakes import RECORDED_ELEMENT_SET, RECORDED_EPOCH
from thrax.ground_stations.catalogue import load_station_catalogue

NOW = RECORDED_EPOCH + timedelta(hours=6)
BALKAN_3 = 69903
STATIONS = {station.id: station for station in load_station_catalogue()}
ADD_BALKAN_3 = {"norad_id": BALKAN_3, "name": "BALKAN-3-SIM", "colour": "teal", "model": "6U"}


class Sky:
    """CelesTrak with one recorded orbit for every satellite it is told of."""

    def __init__(self, *known: int) -> None:
        self.known = set(known)
        self.reachable = True
        self.requests = 0
        self.changes: dict[str, float] = {}

    def source(self, norad_id: int) -> SkySource:
        return SkySource(self, norad_id)


class SkySource:
    def __init__(self, sky: Sky, norad_id: int) -> None:
        self.url = f"test:{norad_id}"
        self._sky, self._norad_id = sky, norad_id

    def fetch(self) -> dict:
        self._sky.requests += 1
        if not self._sky.reachable:
            raise CelesTrakUnavailable("No answer")
        if self._norad_id not in self._sky.known:
            raise NoSuchObject(f"CelesTrak has no orbit for {self._norad_id}.")
        return {
            **RECORDED_ELEMENT_SET,
            **self._sky.changes,
            "NORAD_CAT_ID": self._norad_id,
            "OBJECT_NAME": "BALKAN-3",
        }


def _client(folder: Path, sky: Sky, *, now: datetime = NOW) -> TestClient:
    fleet = FleetFile(folder)
    fleet.load_or_start(NOW)
    app = FastAPI()
    add_fleet_routes(
        app, fleet=fleet, folder=folder, predicted={}, celestrak=sky.source, now=lambda: now
    )
    return TestClient(app)


def test_the_fleet_names_each_spacecraft_and_where_its_records_are(tmp_path: Path) -> None:
    fleet = _client(tmp_path, Sky()).get("/fleet").json()

    assert [(each["norad_id"], each["name"], each["model"]) for each in fleet] == [
        (BALKAN_2, "BALKAN-2-SIM", "6U"),
        (BALKAN_1, "BALKAN-1-SIM", "16U"),
    ]
    assert [each["yamcs_instance"] for each in fleet] == ["thrax", "thrax-62611"]
    assert [each["can_retire"] for each in fleet] == [False, True]


def test_a_satellite_is_looked_up_then_added_with_one_request(tmp_path: Path) -> None:
    sky = Sky(BALKAN_3)
    client = _client(tmp_path, sky)

    found = client.get(f"/fleet/lookup/{BALKAN_3}").json()
    added = client.post("/fleet", json=ADD_BALKAN_3)

    assert (found["object_name"], found["age_hours"], found["problem"]) == ("BALKAN-3", 6, None)
    assert added.status_code == 201
    assert [each.slot for each in FleetFile(tmp_path).load_or_start(NOW)] == [0, 1, 2]
    assert sky.requests == 1


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"norad_id": BALKAN_1}, "BALKAN-1-SIM already flies 62611."),
        ({"name": "BALKAN-1-SIM"}, "There is a BALKAN-1-SIM already."),
        ({"colour": "pink"}, "Another spacecraft has that colour."),
    ],
)
def test_a_duplicate_is_refused_with_its_reason(tmp_path: Path, change: dict, reason: str) -> None:
    client = _client(tmp_path, Sky(BALKAN_3, BALKAN_1))

    refused = client.post("/fleet", json={**ADD_BALKAN_3, **change})

    assert (refused.status_code, refused.json()["detail"]) == (409, reason)
    assert len(client.get("/fleet").json()) == 2


def test_a_name_that_could_pass_for_the_real_satellite_is_refused(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky(BALKAN_3))

    assert client.post("/fleet", json={**ADD_BALKAN_3, "name": "BALKAN-3"}).status_code == 422


def test_an_unknown_number_is_told_from_an_unreachable_celestrak(tmp_path: Path) -> None:
    sky = Sky()
    client = _client(tmp_path, sky)

    unknown = client.get("/fleet/lookup/12345")
    sky.reachable = False
    unreachable = client.get("/fleet/lookup/54321")

    assert (unknown.status_code, unknown.json()["detail"]) == (
        404,
        "CelesTrak has no orbit for 12345.",
    )
    assert unreachable.status_code == 503
    assert "Try again at" in unreachable.json()["detail"]


def test_an_orbit_over_a_week_old_is_shown_but_not_added(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky(BALKAN_3), now=RECORDED_EPOCH + timedelta(days=8))

    assert "8 days old" in client.get(f"/fleet/lookup/{BALKAN_3}").json()["problem"]
    assert client.post("/fleet", json=ADD_BALKAN_3).status_code == 409


def test_a_ninth_spacecraft_is_refused(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky(BALKAN_3))
    _fill(tmp_path, flying=8)

    refused = client.post("/fleet", json=ADD_BALKAN_3)

    assert refused.json()["detail"] == "8 spacecraft are flying. Retire one first."


def test_one_without_an_imager_is_kept_as_such(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky(BALKAN_3))

    added = client.post("/fleet", json={**ADD_BALKAN_3, "model": "8U", "has_imager": False})

    assert (added.json()["model"], added.json()["has_imager"]) == ("8U", False)
    assert [each["has_imager"] for each in client.get("/fleet").json()] == [True, True, False]


def test_every_slot_used_is_refused_even_with_few_flying(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky(BALKAN_3))
    _fill(tmp_path, flying=1, retired=MOST_EVER - 1)

    assert client.post("/fleet", json=ADD_BALKAN_3).status_code == 409


def _fill(folder: Path, *, flying: int, retired: int = 0) -> None:
    FleetFile(folder).write(
        [
            FleetSpacecraft(
                norad_id=BALKAN_2 if slot == 0 else 1000 + slot,
                name=f"TEST-{slot}-SIM",
                colour="sand",
                model="6U",
                slot=slot,
                added_at=NOW,
                retired_at=None if slot < flying else NOW,
            )
            for slot in range(flying + retired)
        ]
    )


def test_a_retired_spacecraft_stays_listed_and_is_never_added_again(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky(BALKAN_1))

    retired = client.post(f"/fleet/{BALKAN_1}/retire")

    assert retired.json()["retired_at"] is not None
    assert client.get("/fleet").json()[1]["name"] == "BALKAN-1-SIM"
    assert client.post(f"/fleet/{BALKAN_1}/retire").status_code == 409
    again = client.get(f"/fleet/lookup/{BALKAN_1}").json()
    assert "was retired" in again["detail"]


def test_balkan_2_sim_cannot_be_retired(tmp_path: Path) -> None:
    assert _client(tmp_path, Sky()).post(f"/fleet/{BALKAN_2}/retire").status_code == 409


def test_added_spacecraft_have_automatic_passes_and_balkan_2_sim_is_flown_by_hand(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path, Sky(BALKAN_3))

    client.post("/fleet", json=ADD_BALKAN_3)

    assert [each["automatic_passes"] for each in client.get("/fleet").json()] == [
        False,
        True,
        True,
    ]


def test_a_fleet_file_written_before_the_switch_reads_as_on_for_every_added_one(
    tmp_path: Path,
) -> None:
    (tmp_path / "fleet.json").write_text(
        '[{"norad_id": 69024, "name": "BALKAN-2-SIM", "colour": "white", "model": "6U",'
        ' "slot": 0, "added_at": "2026-05-03T00:00:00Z"},'
        ' {"norad_id": 62611, "name": "BALKAN-1-SIM", "colour": "pink", "model": "16U",'
        ' "slot": 1, "added_at": "2026-12-19T10:20:38Z"}]'
    )

    fleet = FleetFile(tmp_path).read()

    assert fleet is not None
    assert [each.automatic_passes for each in fleet] == [False, True]
    assert [each.automatic_passes_turned_at for each in fleet] == [None, None]


def test_the_automatic_passes_switch_is_kept_in_the_fleet_file(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky())

    off = client.put(f"/fleet/{BALKAN_1}/automatic-passes", json={"on": False})
    on = client.put(f"/fleet/{BALKAN_2}/automatic-passes", json={"on": True})

    assert off.json()["automatic_passes"] is False
    assert on.json()["automatic_passes"] is True
    kept = FleetFile(tmp_path).read()
    assert kept is not None
    assert [each.automatic_passes for each in kept] == [True, False]
    assert [each.automatic_passes_turned_at for each in kept] == [NOW, NOW]
    assert FleetFile(tmp_path).load_or_start(NOW)[0].automatic_passes_turned_at == NOW


def test_the_switch_of_a_retired_or_unknown_spacecraft_is_refused(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky())
    client.post(f"/fleet/{BALKAN_1}/retire")

    retired = client.put(f"/fleet/{BALKAN_1}/automatic-passes", json={"on": False})
    unknown = client.put(f"/fleet/{BALKAN_3}/automatic-passes", json={"on": False})

    assert retired.status_code == 409
    assert "retired" in retired.json()["detail"]
    assert unknown.status_code == 404


def _pass(station_id: str, aos_min: float, los_min: float) -> StationPass:
    aos, los = (
        datetime(2026, 12, 19, 12, tzinfo=UTC) + timedelta(minutes=each)
        for each in (aos_min, los_min)
    )
    station = STATIONS[station_id]
    return StationPass(
        id=pass_id(station, aos),
        station=station,
        found=Pass(
            aos=aos,
            los=los,
            max_elevation_utc=aos + (los - aos) / 2,
            max_elevation_deg=40,
            aos_azimuth_deg=0,
            los_azimuth_deg=180,
            cut_at_start=False,
            cut_at_end=False,
        ),
    )


def _overlaps(*passes: Sequence[StationPass]) -> list[tuple[str, int, int, float]]:
    noon = datetime(2026, 12, 19, 12, tzinfo=UTC)
    found = station_conflicts(
        dict(enumerate(passes, start=1)), after=noon, until=noon + timedelta(hours=24)
    )
    return [
        (
            each.station_id,
            each.first.norad_id,
            each.second.norad_id,
            (each.end - each.start).total_seconds() / 60,
        )
        for each in found
    ]


def test_two_passes_overlap_from_the_later_aos_to_the_earlier_los() -> None:
    assert _overlaps([_pass("svalbard", 4, 14)], [_pass("svalbard", 0, 10)]) == [
        ("svalbard", 2, 1, 6)
    ]


def test_passes_over_different_stations_or_one_after_the_other_do_not_conflict() -> None:
    assert _overlaps([_pass("svalbard", 0, 10)], [_pass("plana", 0, 10)]) == []
    assert _overlaps([_pass("svalbard", 0, 10)], [_pass("svalbard", 10, 20)]) == []


def test_three_in_view_at_once_are_three_conflicts() -> None:
    three = [[_pass("svalbard", start, start + 10)] for start in (0, 2, 4)]

    assert len(_overlaps(*three)) == 3


def test_the_next_pass_is_one_that_outlasts_the_lost_one() -> None:
    lost = _pass("svalbard", 0, 10)
    neighbour, later = _pass("plana", 5, 12), _pass("dubbo", 60, 70)

    found = next_pass_after([lost, later, neighbour], SpacecraftPass(1, lost))

    assert found is neighbour


def test_a_spacecraft_in_the_fleet_is_never_asked_of_celestrak_again(tmp_path: Path) -> None:
    sky = Sky(BALKAN_1)

    refused = _client(tmp_path, sky).get(f"/fleet/lookup/{BALKAN_1}")

    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "BALKAN-1-SIM already flies 62611.",
    )
    assert sky.requests == 0


def test_an_orbit_above_low_orbit_is_shown_but_not_added(tmp_path: Path) -> None:
    """GPS goes round twice a day: a = (398600.44 x (43082 / 2 pi)^2)^(1/3) = 26,560 km."""
    sky = Sky(BALKAN_3)
    sky.changes = {"MEAN_MOTION": 2.00547, "ECCENTRICITY": 0.0}
    client = _client(tmp_path, sky)

    found = client.get(f"/fleet/lookup/{BALKAN_3}").json()

    assert found["mean_altitude_km"] == pytest.approx(20_182, abs=10)
    assert found["problem"].endswith("Thrax flies low orbits, up to 2,000 km.")
    assert client.post("/fleet", json=ADD_BALKAN_3).status_code == 409


def test_wrong_numbers_stop_before_celestrak_blocks_thrax(tmp_path: Path) -> None:
    sky = Sky()
    client = _client(tmp_path, sky)
    for number in range(20):
        assert client.get(f"/fleet/lookup/{10_000 + number}").status_code == 404

    refused = client.get("/fleet/lookup/20000")

    assert refused.status_code == 503
    assert refused.json()["detail"].startswith("Too many numbers were looked up.")
    assert sky.requests == 20


def test_turning_the_switch_to_where_it_is_already_is_no_turn(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky())

    answer = client.put(f"/fleet/{BALKAN_1}/automatic-passes", json={"on": True})

    assert answer.json()["automatic_passes"] is True
    assert answer.json()["automatic_passes_turned_at"] is None


def test_a_priority_starts_at_normal_and_is_kept_in_the_fleet_file(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky())
    assert [each["priority"] for each in client.get("/fleet").json()] == ["NORMAL", "NORMAL"]

    high = client.put(f"/fleet/{BALKAN_1}/priority", json={"priority": "HIGH"})
    same = client.put(f"/fleet/{BALKAN_2}/priority", json={"priority": "NORMAL"})
    wrong = client.put(f"/fleet/{BALKAN_2}/priority", json={"priority": "URGENT"})

    assert high.json()["priority"] == "HIGH"
    assert same.json()["priority_set_at"] is None
    assert wrong.status_code == 422
    kept = FleetFile(tmp_path).read()
    assert kept is not None
    assert [(each.priority, each.priority_set_at) for each in kept] == [
        ("NORMAL", None),
        ("HIGH", NOW),
    ]


def test_the_priority_of_a_retired_or_unknown_spacecraft_is_refused(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky())
    client.post(f"/fleet/{BALKAN_1}/retire")

    retired = client.put(f"/fleet/{BALKAN_1}/priority", json={"priority": "LOW"})
    unknown = client.put(f"/fleet/{BALKAN_3}/priority", json={"priority": "LOW"})

    assert (retired.status_code, unknown.status_code) == (409, 404)


def test_the_file_keeps_who_added_changed_and_retired_a_spacecraft(tmp_path: Path) -> None:
    client = _client(tmp_path, Sky(BALKAN_3))
    account = "11111111-1111-4111-8111-111111111111"
    headers = {"X-Thrax-Account": account, "X-Thrax-Role": "operator"}
    client.post("/fleet", json=ADD_BALKAN_3, headers=headers)
    client.put(f"/fleet/{BALKAN_3}/automatic-passes", json={"on": False}, headers=headers)
    set_high = client.put(f"/fleet/{BALKAN_3}/priority", json={"priority": "HIGH"}, headers=headers)
    client.post(f"/fleet/{BALKAN_3}/retire", headers=headers)

    first, *_, added = FleetFile(tmp_path).load_or_start(NOW)
    by = {
        added.added_by,
        added.automatic_passes_turned_by,
        added.priority_set_by,
        added.retired_by,
    }
    assert [each and str(each.account) for each in by] == [account]
    assert set_high.json()["priority_set_by"] == {"account": account, "role": "operator"}
    assert (first.added_by, first.priority_set_by) == (None, None)
