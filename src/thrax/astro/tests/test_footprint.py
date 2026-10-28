import math
from datetime import timedelta

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load
from skyfield.toposlib import Geoid

from thrax.astro.footprint import footprint_radius_deg
from thrax.astro.frames import WGS84_EQUATORIAL_RADIUS_KM
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH

# The footprint formula works on a sphere, so the reference does too: a Skyfield geoid with no
# flattening and WGS-84's equatorial radius. The flattening's own effect is measured in the note.
SPHERICAL_EARTH = Geoid("sphere", WGS84_EQUATORIAL_RADIUS_KM * 1000, 1e12)
GEOSTATIONARY_ALTITUDE_KM = 35_786


def point_at_angle(latitude_deg, longitude_deg, angle_deg, bearing_deg):
    """The point `angle_deg` away along a great circle, on a sphere."""
    latitude, longitude = math.radians(latitude_deg), math.radians(longitude_deg)
    angle, bearing = math.radians(angle_deg), math.radians(bearing_deg)
    new_latitude = math.asin(
        math.sin(latitude) * math.cos(angle)
        + math.cos(latitude) * math.sin(angle) * math.cos(bearing)
    )
    new_longitude = longitude + math.atan2(
        math.sin(bearing) * math.sin(angle) * math.cos(latitude),
        math.cos(angle) - math.sin(latitude) * math.sin(new_latitude),
    )
    return math.degrees(new_latitude), math.degrees(new_longitude)


@pytest.mark.parametrize("elevation_mask_deg", [0, 5])
def test_from_the_footprint_edge_balkan_2_sits_at_the_mask_elevation(elevation_mask_deg):
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    satellite = EarthSatellite.from_satrec(satrec, timescale)

    for minutes in range(0, 24 * 60, 97):
        when = timescale.from_datetime(EPOCH + timedelta(minutes=minutes))
        position = satellite.at(when)
        below = SPHERICAL_EARTH.latlon_of(position)
        altitude_km = position.distance().km - WGS84_EQUATORIAL_RADIUS_KM
        radius = footprint_radius_deg(
            altitude_km=altitude_km, elevation_mask_deg=elevation_mask_deg
        )

        for bearing in (0, 72, 144, 216, 288):
            latitude, longitude = point_at_angle(
                below[0].degrees, below[1].degrees, radius, bearing
            )
            observer = SPHERICAL_EARTH.latlon(latitude, longitude)
            elevation, _, _ = (satellite - observer).at(when).altaz()

            assert elevation.degrees == pytest.approx(elevation_mask_deg, abs=0.05), (
                minutes,
                bearing,
            )


def test_a_spacecraft_on_the_ground_sees_nothing():
    assert footprint_radius_deg(altitude_km=0) == pytest.approx(0)


def test_a_higher_orbit_sees_more_of_the_earth():
    radii = [footprint_radius_deg(altitude_km=altitude) for altitude in (300, 500, 800, 2000)]

    assert radii == sorted(radii)


def test_a_geostationary_satellite_sees_81_3_degrees_from_its_point():
    assert footprint_radius_deg(altitude_km=GEOSTATIONARY_ALTITUDE_KM) == pytest.approx(
        81.30, abs=0.01
    )


def test_a_5_degree_mask_shrinks_balkan_2s_footprint_from_22_1_to_17_6_degrees():
    assert footprint_radius_deg(altitude_km=505) == pytest.approx(22.08, abs=0.01)
    assert footprint_radius_deg(altitude_km=505, elevation_mask_deg=5) == pytest.approx(
        17.62, abs=0.01
    )


@pytest.mark.parametrize("altitude_km", [-1, -400])
def test_a_negative_altitude_is_refused(altitude_km):
    with pytest.raises(ValueError, match="altitude"):
        footprint_radius_deg(altitude_km=altitude_km)


def test_a_mask_below_the_horizon_is_refused():
    with pytest.raises(ValueError, match="mask"):
        footprint_radius_deg(altitude_km=505, elevation_mask_deg=-1)
