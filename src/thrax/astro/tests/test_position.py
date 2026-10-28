import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load, wgs84

from thrax.astro.frames import geodetic_position, spherical_position, teme_to_earth_fixed
from thrax.astro.propagation import Orbit

ELEMENT_SET_FILE = (
    Path(__file__).parents[4] / "docs/notes/element-sets/balkan-2-2026-10-27T23-00-01.json"
)
BALKAN_2_ELEMENT_SET = json.loads(ELEMENT_SET_FILE.read_text())["omm"]
EPOCH = datetime(2026, 10, 27, 23, 0, 1, 327680, tzinfo=UTC)
EVERY_10_MINUTES_FOR_3_DAYS = [EPOCH + timedelta(minutes=10 * step) for step in range(3 * 24 * 6)]


def balkan_2_position(utc: datetime):
    state = Orbit(BALKAN_2_ELEMENT_SET).state_at(utc)
    return geodetic_position(teme_to_earth_fixed(state.position_km, utc)), state


def test_balkan_2_stays_between_450_and_550_km_up_for_3_days():
    altitudes = [balkan_2_position(utc)[0].altitude_km for utc in EVERY_10_MINUTES_FOR_3_DAYS]

    assert min(altitudes) > 450
    assert max(altitudes) < 550


def test_balkan_2_flies_between_7_5_and_7_7_km_per_s_for_3_days():
    speeds = [
        balkan_2_position(utc)[1].velocity_km_per_s.magnitude()
        for utc in EVERY_10_MINUTES_FOR_3_DAYS
    ]

    assert min(speeds) > 7.5
    assert max(speeds) < 7.7


def test_balkan_2_geocentric_latitude_never_exceeds_180_minus_its_97_39_degree_inclination():
    # The bound is geometric, so it holds for latitude measured at the Earth's centre. Geodetic
    # latitude on the WGS-84 ellipsoid reaches about 0.05 degrees further.
    latitudes = [
        spherical_position(
            teme_to_earth_fixed(Orbit(BALKAN_2_ELEMENT_SET).state_at(utc).position_km, utc)
        ).latitude_deg
        for utc in EVERY_10_MINUTES_FOR_3_DAYS
    ]

    assert max(abs(latitude) for latitude in latitudes) <= 180 - 97.3903 + 1e-6


def test_position_agrees_with_skyfield_within_0_001_degrees_and_50_m_for_3_days():
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    reference_satellite = EarthSatellite.from_satrec(satrec, timescale)

    for utc in EVERY_10_MINUTES_FOR_3_DAYS:
        ours, _ = balkan_2_position(utc)
        reference = wgs84.geographic_position_of(
            reference_satellite.at(timescale.from_datetime(utc))
        )

        longitude_difference = (ours.longitude_deg - reference.longitude.degrees + 180) % 360 - 180
        assert ours.latitude_deg == pytest.approx(reference.latitude.degrees, abs=0.001), utc
        assert abs(longitude_difference) < 0.001, utc
        assert ours.altitude_km == pytest.approx(reference.elevation.km, abs=0.05), utc
