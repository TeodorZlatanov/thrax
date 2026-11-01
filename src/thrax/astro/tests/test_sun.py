import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from skyfield.api import load, wgs84
from skyfield.framelib import true_equator_and_equinox_of_date

from thrax.astro.frames import GeodeticPosition
from thrax.astro.look_angles import sun_elevation_deg
from thrax.astro.sun import subsolar_point, sun_position

# DE421 for 2026 to 2028 only, cut with `python -m jplephem excerpt`, so no test downloads it.
EPHEMERIS_FILE = Path(__file__).parent / "data/de421-2026-2028.bsp"
START = datetime(2026, 11, 1, tzinfo=UTC)
EVERY_6_HOURS_FOR_A_YEAR = [START + timedelta(hours=6 * step) for step in range(4 * 365)]
EARTH_AXIAL_TILT_DEG = 23.44
AU_KM = 149_597_870.7


def test_the_subsolar_point_agrees_with_skyfield_within_0_02_degrees_for_a_year():
    ephemeris = load(str(EPHEMERIS_FILE))
    earth, sun = ephemeris["earth"], ephemeris["sun"]
    timescale = load.timescale()

    for utc in EVERY_6_HOURS_FOR_A_YEAR:
        ours = subsolar_point(utc)
        apparent = earth.at(timescale.from_datetime(utc)).observe(sun).apparent()
        reference = wgs84.latlon_of(apparent)

        longitude_difference = (ours.longitude_deg - reference[1].degrees + 180) % 360 - 180
        assert ours.latitude_deg == pytest.approx(reference[0].degrees, abs=0.02), utc
        assert abs(longitude_difference) < 0.02, utc


def test_the_sun_position_agrees_with_de421_within_0_02_degrees_and_0_0005_au_for_a_year():
    ephemeris = load(str(EPHEMERIS_FILE))
    earth, sun = ephemeris["earth"], ephemeris["sun"]
    timescale = load.timescale()

    for utc in EVERY_6_HOURS_FOR_A_YEAR:
        ours = sun_position(utc)
        t = timescale.from_datetime(utc)
        apparent = earth.at(t).observe(sun).apparent()
        x, y, z = apparent.frame_xyz(true_equator_and_equinox_of_date).km
        reference_distance = (sun - earth).at(t).distance().km

        cosine = (ours.x * x + ours.y * y + ours.z * z) / (
            ours.magnitude() * math.sqrt(x * x + y * y + z * z)
        )
        assert math.degrees(math.acos(min(cosine, 1))) < 0.02, utc
        assert ours.magnitude() / AU_KM == pytest.approx(reference_distance / AU_KM, abs=0.0005)


def test_the_sun_stays_within_the_tropics():
    latitudes = [subsolar_point(utc).latitude_deg for utc in EVERY_6_HOURS_FOR_A_YEAR]

    assert max(abs(latitude) for latitude in latitudes) <= EARTH_AXIAL_TILT_DEG


@pytest.mark.parametrize(
    "equinox",
    [datetime(2027, 3, 20, 14, 25, tzinfo=UTC), datetime(2027, 9, 23, 6, 2, tzinfo=UTC)],
)
def test_the_sun_crosses_the_equator_within_a_day_of_each_equinox(equinox):
    day_before = subsolar_point(equinox - timedelta(days=1)).latitude_deg
    day_after = subsolar_point(equinox + timedelta(days=1)).latitude_deg

    assert day_before * day_after < 0


def test_at_noon_utc_the_sun_is_near_the_greenwich_meridian():
    # Within the equation of time: at most 16.4 minutes of rotation, about 4.1 degrees.
    assert abs(subsolar_point(datetime(2026, 11, 3, 12, tzinfo=UTC)).longitude_deg) < 4.2


def test_the_suns_elevation_over_a_place_agrees_with_de421_within_0_05_degrees_for_a_year():
    ephemeris = load(str(EPHEMERIS_FILE))
    earth, sun = ephemeris["earth"], ephemeris["sun"]
    timescale = load.timescale()
    kathmandu = GeodeticPosition(latitude_deg=27.7172, longitude_deg=85.3240, altitude_km=1.4)
    observer = earth + wgs84.latlon(27.7172, 85.3240, elevation_m=1400)

    for utc in EVERY_6_HOURS_FOR_A_YEAR:
        altitude, _, _ = observer.at(timescale.from_datetime(utc)).observe(sun).apparent().altaz()

        assert sun_elevation_deg(kathmandu, utc) == pytest.approx(altitude.degrees, abs=0.05), utc
