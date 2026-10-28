import itertools
import math
from datetime import timedelta

import pytest
from sgp4 import omm
from sgp4.wrapper import Satrec

from thrax.astro.frames import geodetic_position, teme_to_earth_fixed
from thrax.astro.ground_track import ground_track, orbit_path
from thrax.astro.orbital_period import semi_major_axis_from_mean_motion, two_body_period
from thrax.astro.propagation import Orbit
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH
from thrax.astro.vector import Vector

SIDEREAL_DAY_S = 86_164.0905
STEP = timedelta(seconds=30)
START = EPOCH + timedelta(hours=7)


def ascending_node_longitudes(orbit: Orbit, hours: int) -> list[float]:
    """Longitudes where the track crosses the equator heading north, interpolated per step."""
    times = [START + STEP * step for step in range(hours * 120)]
    track = ground_track(orbit, times)
    crossings = []
    for before, after in itertools.pairwise(track):
        if before.latitude_deg < 0 <= after.latitude_deg:
            fraction = -before.latitude_deg / (after.latitude_deg - before.latitude_deg)
            east = (after.longitude_deg - before.longitude_deg + 180) % 360 - 180
            crossings.append(before.longitude_deg + fraction * east)
    return crossings


def test_the_track_is_the_position_at_each_time():
    orbit = Orbit(BALKAN_2_ELEMENT_SET)
    times = [START + STEP * step for step in range(5)]

    for point, when in zip(ground_track(orbit, times), times, strict=True):
        expected = geodetic_position(teme_to_earth_fixed(orbit.state_at(when).position_km, when))
        assert point == expected


def test_each_orbit_crosses_the_equator_23_68_degrees_further_west():
    # The Earth turns west under the orbit for one nodal period, and the orbit plane itself turns
    # east by SGP4's node rate, the drift that keeps a Sun-synchronous orbit in step with the Sun.
    orbit = Orbit(BALKAN_2_ELEMENT_SET)
    satellite = Satrec()
    omm.initialize(satellite, BALKAN_2_ELEMENT_SET)
    nodal_period_min = 5683.09 / 60
    earth_turn_deg = 360 * nodal_period_min * 60 / SIDEREAL_DAY_S
    plane_turn_deg = math.degrees(satellite.nodedot * nodal_period_min)

    crossings = ascending_node_longitudes(orbit, hours=8)
    shifts = [(a - b + 180) % 360 - 180 for a, b in itertools.pairwise(crossings)]

    assert len(shifts) >= 4
    for shift in shifts:
        assert shift == pytest.approx(earth_turn_deg - plane_turn_deg, abs=0.01)


def test_the_orbit_path_stays_between_450_and_550_km_and_starts_at_the_spacecraft():
    orbit = Orbit(BALKAN_2_ELEMENT_SET)

    path = orbit_path(orbit, at=START, step=STEP)

    here = geodetic_position(teme_to_earth_fixed(orbit.state_at(START).position_km, START))
    assert path[0] == here
    assert all(450 < point.altitude_km < 550 for point in path)


def test_the_orbit_path_ends_one_period_on_within_30_km_of_where_it_started():
    # SGP4's orbit takes 3.6 s longer than the two-body period, so the ring falls about 27 km
    # short of closing; the drawn ring joins the gap.
    orbit = Orbit(BALKAN_2_ELEMENT_SET)

    path = orbit_path(orbit, at=START, step=STEP)

    first = teme_to_earth_fixed(orbit.state_at(START).position_km, START)
    last = teme_to_earth_fixed(orbit.state_at(START + orbit.period()).position_km, START)
    assert path[-1] == geodetic_position(last)
    gap = Vector(last.x - first.x, last.y - first.y, last.z - first.z)
    assert gap.magnitude() < 30


def test_the_orbit_period_is_the_two_body_period_of_the_mean_motion():
    expected = two_body_period(
        semi_major_axis_km=semi_major_axis_from_mean_motion(
            mean_motion_rev_per_day=float(BALKAN_2_ELEMENT_SET["MEAN_MOTION"])
        )
    )

    assert Orbit(BALKAN_2_ELEMENT_SET).period().total_seconds() == pytest.approx(expected, abs=0.01)
