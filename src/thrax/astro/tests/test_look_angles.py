from datetime import timedelta

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load, wgs84

from thrax.astro.frames import GeodeticPosition, geodetic_position, teme_to_earth_fixed
from thrax.astro.look_angles import compass_point, earth_fixed_position, look_angles
from thrax.astro.propagation import Orbit
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH
from thrax.astro.vector import Vector

# The six stations of `stations.yaml`, as plain coordinates so this test stays inside `astro`.
STATIONS = {
    "plana": GeodeticPosition(42.487, 23.408, 1.100),
    "svalbard": GeodeticPosition(78.2298, 15.4078, 0.450),
    "punta-arenas": GeodeticPosition(-52.9356, -70.8733, 0.0),
    "hartebeesthoek": GeodeticPosition(-25.8872, 27.7077, 1.555),
    "dubbo": GeodeticPosition(-32.2569, 148.6011, 0.275),
    "satnogs-4111": GeodeticPosition(42.48304, 23.445813, 1.100),
}
PLANA = STATIONS["plana"]


def unit_up(station: GeodeticPosition, distance_km: float) -> Vector:
    """The Earth-fixed point `distance_km` straight up the WGS-84 normal from a station."""
    return earth_fixed_position(
        GeodeticPosition(
            station.latitude_deg, station.longitude_deg, station.altitude_km + distance_km
        )
    )


@pytest.mark.parametrize("name", list(STATIONS))
def test_look_angles_agree_with_skyfield_for_a_day(name):
    station = STATIONS[name]
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    satellite = EarthSatellite.from_satrec(satrec, timescale)
    observer = wgs84.latlon(
        station.latitude_deg, station.longitude_deg, elevation_m=station.altitude_km * 1000
    )
    orbit = Orbit(BALKAN_2_ELEMENT_SET)

    for minutes in range(0, 24 * 60, 7):
        utc = EPOCH + timedelta(minutes=minutes)
        spacecraft = teme_to_earth_fixed(orbit.state_at(utc).position_km, utc)
        ours = look_angles(station, spacecraft)
        elevation, azimuth, distance = (
            (satellite - observer).at(timescale.from_datetime(utc)).altaz()
        )

        assert ours.elevation_deg == pytest.approx(elevation.degrees, abs=0.01), minutes
        assert ours.range_km == pytest.approx(distance.km, abs=0.1), minutes
        if ours.elevation_deg < 85:
            difference = (ours.azimuth_deg - azimuth.degrees + 180) % 360 - 180
            assert difference == pytest.approx(0, abs=0.01), minutes


@pytest.mark.parametrize("name", list(STATIONS))
def test_a_station_position_matches_skyfield_within_1_m(name):
    station = STATIONS[name]
    reference = wgs84.latlon(
        station.latitude_deg, station.longitude_deg, elevation_m=station.altitude_km * 1000
    ).itrs_xyz.km

    ours = earth_fixed_position(station)

    assert [ours.x, ours.y, ours.z] == pytest.approx(list(reference), abs=0.001)


@pytest.mark.parametrize("name", list(STATIONS))
def test_a_station_position_converts_back_to_its_coordinates(name):
    station = STATIONS[name]

    back = geodetic_position(earth_fixed_position(station))

    assert back.latitude_deg == pytest.approx(station.latitude_deg, abs=1e-9)
    assert back.longitude_deg == pytest.approx(station.longitude_deg, abs=1e-9)
    assert back.altitude_km == pytest.approx(station.altitude_km, abs=1e-6)


def test_a_spacecraft_straight_overhead_is_at_90_degrees():
    assert look_angles(PLANA, unit_up(PLANA, 500)).elevation_deg == pytest.approx(90)


def test_a_point_due_north_on_the_horizon_plane_is_at_elevation_0_and_azimuth_0():
    station = GeodeticPosition(0, 0, 0)

    angles = look_angles(station, Vector(6378.137, 0, 1))

    assert angles.elevation_deg == pytest.approx(0, abs=1e-9)
    assert angles.azimuth_deg == pytest.approx(0, abs=1e-9)
    assert angles.range_km == pytest.approx(1)


def test_a_point_due_east_is_at_azimuth_90():
    station = GeodeticPosition(0, 0, 0)

    angles = look_angles(station, Vector(6378.137, 1, 0))

    assert angles.azimuth_deg == pytest.approx(90)
    assert angles.elevation_deg == pytest.approx(0, abs=1e-3)


@pytest.mark.parametrize(
    ("azimuth_deg", "name"),
    [(0, "N"), (11.24, "N"), (11.26, "NNE"), (90, "E"), (200, "SSW"), (348.76, "N"), (359, "N")],
)
def test_compass_points(azimuth_deg, name):
    assert compass_point(azimuth_deg) == name


def test_every_22_5_degrees_is_the_next_compass_point():
    names = [compass_point(step * 22.5) for step in range(16)]

    assert names == [
        "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
        "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
    ]  # fmt: skip
