from datetime import timedelta

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load, wgs84
from skyfield.framelib import itrs

from thrax.astro.frames import EarthFixedState, GeodeticPosition, teme_state_to_earth_fixed
from thrax.astro.look_angles import earth_fixed_position
from thrax.astro.propagation import Orbit
from thrax.astro.range_rate import doppler_shift, range_rate
from thrax.astro.tests.test_look_angles import STATIONS
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH
from thrax.astro.vector import Vector

EVERY_MINUTE_FOR_A_DAY = [EPOCH + timedelta(minutes=minutes) for minutes in range(24 * 60)]
UHF_MHZ = 401.360


def skyfield_satellite():
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    return EarthSatellite.from_satrec(satrec, timescale), timescale


def test_the_earth_fixed_velocity_agrees_with_skyfield_s_itrs_velocity_within_1_m_per_s():
    satellite, timescale = skyfield_satellite()
    orbit = Orbit(BALKAN_2_ELEMENT_SET)
    times = EVERY_MINUTE_FOR_A_DAY[::10]
    _, reference = satellite.at(timescale.from_datetimes(times)).frame_xyz_and_velocity(itrs)

    for index, utc in enumerate(times):
        ours = teme_state_to_earth_fixed(orbit.state_at(utc), utc).velocity_km_per_s
        expected = reference.km_per_s[:, index]

        assert [ours.x, ours.y, ours.z] == pytest.approx(list(expected), abs=0.001), utc


@pytest.mark.parametrize("name", list(STATIONS))
def test_range_rate_agrees_with_skyfield_within_1_m_per_s_every_minute_for_a_day(name):
    station = STATIONS[name]
    satellite, timescale = skyfield_satellite()
    observer = wgs84.latlon(
        station.latitude_deg, station.longitude_deg, elevation_m=station.altitude_km * 1000
    )
    orbit = Orbit(BALKAN_2_ELEMENT_SET)
    *_, reference = (
        (satellite - observer)
        .at(timescale.from_datetimes(EVERY_MINUTE_FOR_A_DAY))
        .frame_latlon_and_rates(observer)
    )

    for index, utc in enumerate(EVERY_MINUTE_FOR_A_DAY):
        ours = range_rate(station, teme_state_to_earth_fixed(orbit.state_at(utc), utc))

        assert ours == pytest.approx(reference.km_per_s[index], abs=0.001), utc


def flying(station: GeodeticPosition, *, toward_station_km_per_s: float) -> EarthFixedState:
    """500 km straight above `station`, moving straight down toward it (or up, if negative)."""
    station_km = earth_fixed_position(station)
    length = station_km.magnitude()
    up = Vector(station_km.x / length, station_km.y / length, station_km.z / length)
    return EarthFixedState(
        position_km=Vector(
            station_km.x + 500 * up.x, station_km.y + 500 * up.y, station_km.z + 500 * up.z
        ),
        velocity_km_per_s=Vector(
            -toward_station_km_per_s * up.x,
            -toward_station_km_per_s * up.y,
            -toward_station_km_per_s * up.z,
        ),
    )


def test_moving_across_the_line_of_sight_leaves_the_range_unchanged():
    station = GeodeticPosition(0, 0, 0)
    overhead = EarthFixedState(Vector(6878.137, 0, 0), Vector(0, 7.6, 0))

    assert range_rate(station, overhead) == pytest.approx(0)


def test_an_approaching_spacecraft_has_a_negative_range_rate_and_a_positive_doppler_shift():
    station = GeodeticPosition(0, 0, 0)

    rate = range_rate(station, flying(station, toward_station_km_per_s=6))

    assert rate == pytest.approx(-6)
    # 401.36 MHz * 6 / 299,792.458 = 8,032.8 Hz.
    assert doppler_shift(UHF_MHZ, rate) == pytest.approx(8032.8, abs=0.1)


def test_a_receding_spacecraft_has_a_positive_range_rate_and_a_negative_doppler_shift():
    station = GeodeticPosition(0, 0, 0)

    rate = range_rate(station, flying(station, toward_station_km_per_s=-3))

    assert rate == pytest.approx(3)
    # 401.36 MHz * 3 / 299,792.458 = 4,016.4 Hz.
    assert doppler_shift(UHF_MHZ, rate) == pytest.approx(-4016.4, abs=0.1)


def test_a_station_at_rest_relative_to_the_spacecraft_has_no_doppler_shift():
    assert doppler_shift(UHF_MHZ, 0.0) == 0
