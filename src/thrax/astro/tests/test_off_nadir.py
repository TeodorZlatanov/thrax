"""The off-nadir angle, and the elevation that matches it, against Skyfield's geometry."""

import math
from datetime import timedelta

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load, wgs84
from skyfield.framelib import itrs

from thrax.astro.frames import WGS84_EQUATORIAL_RADIUS_KM, GeodeticPosition, teme_to_earth_fixed
from thrax.astro.look_angles import earth_fixed_position
from thrax.astro.off_nadir import elevation_at_off_nadir_deg, off_nadir_deg
from thrax.astro.propagation import Orbit
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH

SOFIA = GeodeticPosition(latitude_deg=42.6977, longitude_deg=23.3219, altitude_km=0.0)


def test_straight_down_is_90_degrees_up_and_the_limit_at_510_km_is_57_degrees():
    assert elevation_at_off_nadir_deg(off_nadir_deg=0, altitude_km=510) == pytest.approx(90)
    assert elevation_at_off_nadir_deg(off_nadir_deg=30, altitude_km=510) == pytest.approx(
        57.32, abs=0.01
    )


def test_a_look_past_the_horizon_is_refused():
    with pytest.raises(ValueError, match="misses the Earth"):
        elevation_at_off_nadir_deg(off_nadir_deg=70, altitude_km=510)


def test_the_off_nadir_angle_and_its_elevation_agree_with_skyfield_over_sofia_for_a_day():
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    satellite = EarthSatellite.from_satrec(satrec, timescale)
    place = wgs84.latlon(SOFIA.latitude_deg, SOFIA.longitude_deg)
    ground = earth_fixed_position(SOFIA)
    orbit = Orbit(BALKAN_2_ELEMENT_SET)
    seen = high = 0

    for minutes in range(0, 24 * 60):
        utc = EPOCH + timedelta(minutes=minutes)
        at = timescale.from_datetime(utc)
        elevation = (satellite - place).at(at).altaz()[0].degrees
        if elevation < 10:
            continue
        seen += 1
        spacecraft = teme_to_earth_fixed(orbit.state_at(utc).position_km, utc)
        theirs_spacecraft = satellite.at(at).frame_xyz(itrs).km
        sight = place.itrs_xyz.km - theirs_spacecraft
        cosine = -sum(sight * theirs_spacecraft) / (
            math.hypot(*sight) * math.hypot(*theirs_spacecraft)
        )
        expected = math.degrees(math.acos(cosine))

        ours = off_nadir_deg(spacecraft, ground)
        altitude = spacecraft.magnitude() - WGS84_EQUATORIAL_RADIUS_KM

        assert ours == pytest.approx(expected, abs=0.01), minutes
        # The sphere's radius differs from Sofia's by 9 km. Near the 57° the mask works at, that
        # moves the elevation by under 0.3°; low on the horizon, by twice that.
        if elevation > 45:
            high += 1
            assert elevation_at_off_nadir_deg(off_nadir_deg=ours, altitude_km=altitude) == (
                pytest.approx(elevation, abs=0.3)
            ), minutes
    assert seen > 5
    assert high > 0
