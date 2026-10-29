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


UHF_RECEIVE_FIGURES = [
    "antenna_gain",
    "system_noise_temperature",
    "polarisation_loss",
    "atmospheric_and_ionospheric_loss",
    "pointing_and_cable_loss",
    "required_eb_n0",
    "implementation_loss",
]


def test_every_station_has_every_uhf_receive_figure_with_a_source():
    for station in load_station_catalogue():
        for figure in UHF_RECEIVE_FIGURES:
            assert getattr(station.uhf_receive, figure).source.name, (station.name, figure)


def test_the_yagi_stations_and_the_satnogs_omni_take_their_own_gain_and_noise_temperature():
    stations = {station.name: station.uhf_receive for station in load_station_catalogue()}

    for name in THE_SIX_STATIONS[:5]:
        assert stations[name].antenna_gain.dbic == 15.5
        assert stations[name].system_noise_temperature.kelvin == 225
    plyachka = stations["SatNOGS Plyachka"]
    assert plyachka.antenna_gain.dbic == 2.0
    assert "UHF Omni antenna" in plyachka.antenna_gain.source.name
    assert plyachka.system_noise_temperature.kelvin == 400


def test_every_station_shares_the_losses_and_the_eb_n0_the_modem_needs():
    for station in load_station_catalogue():
        receive = station.uhf_receive
        assert receive.polarisation_loss.db == 3.0
        assert receive.atmospheric_and_ionospheric_loss.db == 0.5
        assert receive.pointing_and_cable_loss.db == 1.0
        assert receive.required_eb_n0.db == 13.4
        assert receive.implementation_loss.db == 1.0


def test_a_station_without_a_receive_figure_is_refused_naming_the_station_and_field(tmp_path):
    def drop_noise_temperature(stations):
        del stations[2]["uhf_receive"]["system_noise_temperature"]

    with pytest.raises(
        StationCatalogueError, match=r"Punta Arenas.*uhf_receive\.system_noise_temperature"
    ):
        load_station_catalogue(catalogue_with(tmp_path, drop_noise_temperature))


def test_an_out_of_range_receive_figure_is_refused_naming_the_station_and_field(tmp_path):
    def gain_a_dish_could_not_reach(stations):
        stations[5]["uhf_receive"]["antenna_gain"]["dbic"] = 60

    with pytest.raises(
        StationCatalogueError, match=r"SatNOGS Plyachka.*uhf_receive\.antenna_gain\.dbic"
    ):
        load_station_catalogue(catalogue_with(tmp_path, gain_a_dish_could_not_reach))


def test_a_negative_loss_is_refused_naming_the_station_and_field(tmp_path):
    def loss_that_adds_signal(stations):
        stations[0]["uhf_receive"]["polarisation_loss"]["db"] = -3

    with pytest.raises(StationCatalogueError, match=r"Plana.*uhf_receive\.polarisation_loss\.db"):
        load_station_catalogue(catalogue_with(tmp_path, loss_that_adds_signal))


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
