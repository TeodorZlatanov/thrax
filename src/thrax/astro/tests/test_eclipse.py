from datetime import timedelta
from itertools import pairwise

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load
from skyfield.searchlib import find_discrete

from thrax.astro.eclipse import EARTH_RADIUS_KM, find_eclipses, shadow
from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH
from thrax.astro.tests.test_sun import EPHEMERIS_FILE
from thrax.astro.vector import Vector

SEVEN_DAYS = timedelta(days=7)
ORBIT = Orbit(BALKAN_2_ELEMENT_SET)
SUN = Vector(149_600_000, 0, 0)


def in_eclipse(utc) -> bool:
    return shadow(ORBIT.state_at(utc).position_km, sun_position(utc)).in_eclipse


@pytest.fixture(scope="module")
def seven_days_of_eclipses():
    return find_eclipses(ORBIT, start=EPOCH, end=EPOCH + SEVEN_DAYS)


@pytest.fixture(scope="module")
def skyfield_changes():
    """Skyfield's sunlit-to-shadow changes over the same 7 days, as (time, now sunlit)."""
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    satellite = EarthSatellite.from_satrec(satrec, timescale)
    ephemeris = load(str(EPHEMERIS_FILE))

    class Sunlit:
        """Skyfield's sunlit test, with the step its search samples at."""

        step_days = 60 / 86_400

        def __call__(self, t):
            return satellite.at(t).is_sunlit(ephemeris)

    times, values = find_discrete(
        timescale.from_datetime(EPOCH), timescale.from_datetime(EPOCH + SEVEN_DAYS), Sunlit()
    )
    return list(zip(times.utc_datetime(), values, strict=True))


def test_on_the_sun_side_the_spacecraft_is_sunlit_whatever_its_distance_from_the_axis():
    for offset in (0, 3000, 6000, 9000):
        assert not shadow(Vector(7000, offset, 0), SUN).in_eclipse


def test_straight_behind_the_earth_the_spacecraft_is_in_eclipse():
    behind = shadow(Vector(-7000, 0, 0), SUN)

    assert behind.in_eclipse
    assert behind.sunward_km == pytest.approx(-7000)
    assert behind.axis_distance_km == pytest.approx(0)


def test_behind_the_earth_but_outside_its_radius_the_spacecraft_is_sunlit():
    beside = shadow(Vector(-3000, 6400, 0), SUN)

    assert beside.axis_distance_km == pytest.approx(6400)
    assert beside.axis_distance_km > EARTH_RADIUS_KM
    assert not beside.in_eclipse


def test_eclipses_agree_with_skyfield_within_10_seconds_over_7_days(
    seven_days_of_eclipses, skyfield_changes
):
    ours = [
        (moment, sunlit)
        for eclipse in seven_days_of_eclipses
        for moment, sunlit in (
            (eclipse.entry, False),
            (eclipse.exit, True),
        )
        if not (eclipse.cut_at_start and not sunlit) and not (eclipse.cut_at_end and sunlit)
    ]

    assert len(ours) == len(skyfield_changes)
    for (our_time, our_sunlit), (their_time, their_sunlit) in zip(
        ours, skyfield_changes, strict=True
    ):
        assert our_sunlit == their_sunlit
        assert abs((our_time - their_time).total_seconds()) < 10, our_time


def test_every_eclipse_lasts_30_to_40_minutes_once_an_orbit(seven_days_of_eclipses):
    whole = [e for e in seven_days_of_eclipses if not (e.cut_at_start or e.cut_at_end)]
    period = ORBIT.period()

    for eclipse in whole:
        assert timedelta(minutes=30) < eclipse.exit - eclipse.entry < timedelta(minutes=40)
    for earlier, later in pairwise(whole):
        assert later.entry - earlier.entry == pytest.approx(period, abs=timedelta(minutes=1))


def test_inside_each_eclipse_it_is_dark_and_a_second_outside_it_is_sunlit(seven_days_of_eclipses):
    for eclipse in seven_days_of_eclipses[1:-1]:
        assert in_eclipse(eclipse.entry + (eclipse.exit - eclipse.entry) / 2)
        assert not in_eclipse(eclipse.entry - timedelta(seconds=1))
        assert not in_eclipse(eclipse.exit + timedelta(seconds=1))


def test_an_eclipse_under_way_at_the_start_is_cut_there_and_marked(seven_days_of_eclipses):
    second = seven_days_of_eclipses[1]
    start = second.entry + timedelta(minutes=5)

    first = find_eclipses(ORBIT, start=start, end=start + timedelta(hours=2))[0]

    assert first.cut_at_start
    assert first.entry == start
    assert abs((first.exit - second.exit).total_seconds()) < 0.2
    assert not first.cut_at_end
