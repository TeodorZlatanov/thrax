import copy
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from thrax.flight_dynamics.app import create_app
from thrax.flight_dynamics.tests.fakes import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    FakeCelesTrak,
    FakeSimClock,
    no_eclipses,
    no_passes,
)
from thrax.ground_stations.catalogue import (
    STATION_CATALOGUE_FILE,
    StationCatalogueError,
    load_station_catalogue,
)

THE_SIX_STATIONS = [
    "Plana",
    "Svalbard",
    "Punta Arenas",
    "Hartebeesthoek",
    "Dubbo",
    "SatNOGS Plyachka",
]


def catalogue_with(tmp_path: Path, change) -> Path:
    catalogue = yaml.safe_load(STATION_CATALOGUE_FILE.read_text())
    changed = copy.deepcopy(catalogue)
    change(changed["stations"])
    path = tmp_path / "stations.yaml"
    path.write_text(yaml.safe_dump(changed))
    return path


def test_flight_dynamics_serves_the_six_stations_with_a_source_for_every_value(tmp_path):
    clock = FakeSimClock(RECORDED_EPOCH + timedelta(hours=1))
    app = create_app(
        celestrak=FakeCelesTrak(RECORDED_ELEMENT_SET),
        store_folder=tmp_path,
        sim_clock=clock,
        pass_finder=no_passes,
        eclipse_finder=no_eclipses,
    )

    with TestClient(app) as client:
        stations = client.get("/stations").json()["stations"]

    assert [station["name"] for station in stations] == THE_SIX_STATIONS
    for station in stations:
        for value in ("location", "altitude", "elevation_mask", "bands"):
            assert station[value]["source"]["name"], (station["name"], value)


def test_the_satnogs_station_uses_its_published_min_horizon_and_the_rest_use_5_degrees():
    stations = {station.name: station for station in load_station_catalogue()}

    assert stations["SatNOGS Plyachka"].elevation_mask.degrees == 5
    assert "min_horizon" in stations["SatNOGS Plyachka"].elevation_mask.source.name
    for name in THE_SIX_STATIONS[:5]:
        assert stations[name].elevation_mask.degrees == 5
        assert stations[name].elevation_mask.source.name == "Thrax default (PRD F4)"


def test_a_station_without_a_location_source_is_refused_naming_the_station_and_field(tmp_path):
    def drop_source(stations):
        del stations[1]["location"]["source"]

    with pytest.raises(StationCatalogueError, match=r"Svalbard.*location\.source"):
        load_station_catalogue(catalogue_with(tmp_path, drop_source))


def test_a_latitude_beyond_90_degrees_is_refused_naming_the_station_and_field(tmp_path):
    def move_off_the_earth(stations):
        stations[4]["location"]["latitude_deg"] = -132.25

    with pytest.raises(StationCatalogueError, match=r"Dubbo.*location\.latitude_deg"):
        load_station_catalogue(catalogue_with(tmp_path, move_off_the_earth))


def test_flight_dynamics_does_not_start_with_a_bad_catalogue(tmp_path):
    def drop_name(stations):
        del stations[0]["name"]

    with pytest.raises(StationCatalogueError, match=r"plana.*name"):
        create_app(
            celestrak=FakeCelesTrak(RECORDED_ELEMENT_SET),
            store_folder=tmp_path,
            sim_clock=FakeSimClock(RECORDED_EPOCH),
            pass_finder=no_passes,
            eclipse_finder=no_eclipses,
            station_catalogue=catalogue_with(tmp_path, drop_name),
        )
