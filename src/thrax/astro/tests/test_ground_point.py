import math
from datetime import timedelta

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load, wgs84

from thrax.astro.frames import teme_state_to_earth_fixed
from thrax.astro.ground_point import ground_point
from thrax.astro.propagation import Orbit
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH
from thrax.astro.vector import Vector

EVERY_10_MINUTES_FOR_A_DAY = [EPOCH + timedelta(minutes=10 * step) for step in range(24 * 6)]


def straight_down(utc):
    state = teme_state_to_earth_fixed(Orbit(BALKAN_2_ELEMENT_SET).state_at(utc), utc)
    magnitude = state.position_km.magnitude()
    down = Vector(
        x=-state.position_km.x / magnitude,
        y=-state.position_km.y / magnitude,
        z=-state.position_km.z / magnitude,
    )
    return state, down


def test_looking_at_the_earths_centre_meets_skyfields_subpoint_within_0_05_degrees():
    # Towards the centre isn't quite along the ellipsoid's normal: up to 2 km apart at 500 km.
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    reference_satellite = EarthSatellite.from_satrec(satrec, timescale)

    for utc in EVERY_10_MINUTES_FOR_A_DAY:
        state, down = straight_down(utc)
        point = ground_point(state, down)
        reference = wgs84.subpoint_of(reference_satellite.at(timescale.from_datetime(utc)))

        assert point is not None
        difference = (point.position.longitude_deg - reference.longitude.degrees + 180) % 360 - 180
        assert point.position.latitude_deg == pytest.approx(reference.latitude.degrees, abs=0.05)
        # A degree of longitude shrinks towards the poles, so compare the distance it makes.
        assert abs(difference) * math.cos(math.radians(point.position.latitude_deg)) < 0.05


def test_straight_down_the_slant_range_is_the_altitude():
    state, down = straight_down(EPOCH)
    point = ground_point(state, down)

    assert point is not None
    assert 450 < point.slant_range_km < 550


def test_looking_away_from_the_earth_meets_nothing():
    state, down = straight_down(EPOCH)
    up = Vector(x=-down.x, y=-down.y, z=-down.z)

    assert ground_point(state, up) is None


def test_the_heading_follows_the_ground_track():
    # BALKAN-2 is retrograde at 97.4°: heading a little west of north going
    # north, and a little west of south going south.
    state, down = straight_down(EPOCH)
    point = ground_point(state, down)
    later = ground_point(*straight_down(EPOCH + timedelta(seconds=10)))

    assert point is not None and later is not None
    going_north = later.position.latitude_deg > point.position.latitude_deg
    if going_north:
        assert 270 < point.heading_deg < 360
    else:
        assert 180 < point.heading_deg < 270
