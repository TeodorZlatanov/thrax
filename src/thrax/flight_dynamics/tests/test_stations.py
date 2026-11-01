import copy
from datetime import UTC, datetime, timedelta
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


def test_the_committed_catalogue_plans_no_maintenance():
    for station in load_station_catalogue():
        assert station.maintenance_windows == [], station.name


def with_windows(index: int, *windows: dict):
    def change(stations):
        stations[index]["maintenance_windows"] = list(windows)

    return change


def window(start: str, end: str, reason: str = "Antenna service") -> dict:
    return {"start": start, "end": end, "reason": reason}


def test_maintenance_windows_load_as_aware_utc(tmp_path):
    path = catalogue_with(
        tmp_path,
        with_windows(
            3,
            window("2026-10-29T14:00:00Z", "2026-10-29T16:00:00Z"),
            window("2026-10-30T10:00:00+02:00", "2026-10-30T11:00:00+02:00", "Rotator check"),
        ),
    )

    hartebeesthoek = load_station_catalogue(path)[3]

    first, second = hartebeesthoek.maintenance_windows
    assert (first.start, first.end, first.reason) == (
        datetime(2026, 10, 29, 14, tzinfo=UTC),
        datetime(2026, 10, 29, 16, tzinfo=UTC),
        "Antenna service",
    )
    assert second.start == datetime(2026, 10, 30, 8, tzinfo=UTC)
    assert second.start.utcoffset() == timedelta(0)


def test_windows_that_touch_end_to_start_are_fine(tmp_path):
    path = catalogue_with(
        tmp_path,
        with_windows(
            0,
            window("2026-10-29T14:00:00Z", "2026-10-29T16:00:00Z"),
            window("2026-10-29T16:00:00Z", "2026-10-29T17:00:00Z"),
        ),
    )

    assert len(load_station_catalogue(path)[0].maintenance_windows) == 2


@pytest.mark.parametrize(
    "end", ["2026-10-29T14:00:00Z", "2026-10-29T13:00:00Z"], ids=["at", "before"]
)
def test_a_window_ending_at_or_before_its_start_is_refused_naming_the_station(tmp_path, end):
    path = catalogue_with(tmp_path, with_windows(4, window("2026-10-29T14:00:00Z", end)))

    with pytest.raises(StationCatalogueError, match=r"Dubbo.*maintenance_windows\.0.*end"):
        load_station_catalogue(path)


def test_a_window_without_a_reason_is_refused_naming_the_station(tmp_path):
    path = catalogue_with(
        tmp_path, with_windows(1, window("2026-10-29T14:00:00Z", "2026-10-29T15:00:00Z", "  "))
    )

    with pytest.raises(StationCatalogueError, match=r"Svalbard.*maintenance_windows\.0\.reason"):
        load_station_catalogue(path)


def test_a_window_without_a_time_zone_is_refused_naming_the_station(tmp_path):
    path = catalogue_with(
        tmp_path, with_windows(2, window("2026-10-29T14:00:00", "2026-10-29T15:00:00Z"))
    )

    with pytest.raises(StationCatalogueError, match=r"Punta Arenas.*maintenance_windows\.0\.start"):
        load_station_catalogue(path)


def test_overlapping_windows_are_refused_naming_the_station_and_both_windows(tmp_path):
    path = catalogue_with(
        tmp_path,
        with_windows(
            5,
            window("2026-10-29T14:00:00Z", "2026-10-29T16:00:00Z"),
            window("2026-10-29T15:59:00Z", "2026-10-29T17:00:00Z"),
        ),
    )

    with pytest.raises(
        StationCatalogueError,
        match=r"SatNOGS Plyachka.*maintenance_windows.*14:00:00.*overlaps.*15:59:00",
    ):
        load_station_catalogue(path)


def test_the_five_yagi_stations_transmit_50_w_into_their_yagi_and_plyachka_is_receive_only():
    stations = {station.name: station for station in load_station_catalogue()}

    assert [name for name, station in stations.items() if not station.can_transmit] == [
        "SatNOGS Plyachka"
    ]
    for name, station in stations.items():
        if station.can_transmit:
            transmit = station.uhf_transmit
            assert transmit is not None
            assert transmit.transmit_power.watts == 50, name
            assert transmit.antenna_gain.dbic == station.uhf_receive.antenna_gain.dbic, name
            assert transmit.transmit_power.source.name.startswith("Thrax assumption"), name
            assert transmit.antenna_gain.source.name.startswith("Thrax assumption"), name


def test_a_station_must_say_whether_it_transmits(tmp_path):
    def drop_transmit(stations):
        del stations[1]["uhf_transmit"]

    with pytest.raises(StationCatalogueError, match=r"Svalbard.*uhf_transmit"):
        load_station_catalogue(catalogue_with(tmp_path, drop_transmit))


def test_four_stations_receive_s_band_each_with_its_g_over_t_and_its_source():
    stations = {station.id: station for station in load_station_catalogue()}

    with_sband = {
        station_id: station.sband_receive.g_over_t.db_per_k
        for station_id, station in stations.items()
        if station.sband_receive is not None
    }

    assert with_sband == {
        "plana": 14.5,
        "svalbard": 13.5,
        "punta-arenas": 13.5,
        "hartebeesthoek": 22.4,
    }
    assert not stations["dubbo"].has_sband
    assert not stations["satnogs-4111"].has_sband
    assert all(
        station.sband_receive.g_over_t.source.name
        for station in stations.values()
        if station.sband_receive is not None
    )
