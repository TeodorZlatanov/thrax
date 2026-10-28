from datetime import timedelta

import pytest
from sgp4 import omm
from sgp4.api import Satrec
from skyfield.api import EarthSatellite, load, wgs84

from thrax.astro.frames import GeodeticPosition, teme_to_earth_fixed
from thrax.astro.look_angles import look_angles
from thrax.astro.passes import PassStation, find_passes
from thrax.astro.propagation import Orbit
from thrax.astro.tests.test_look_angles import STATIONS
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH

MASK_DEG = 5
SEVEN_DAYS = timedelta(days=7)
ORBIT = Orbit(BALKAN_2_ELEMENT_SET)


def elevation(station: GeodeticPosition, utc) -> float:
    return look_angles(
        station, teme_to_earth_fixed(ORBIT.state_at(utc).position_km, utc)
    ).elevation_deg


@pytest.fixture(scope="module")
def seven_days_of_passes():
    stations = [PassStation(position, MASK_DEG) for position in STATIONS.values()]
    found = find_passes(ORBIT, stations, start=EPOCH, end=EPOCH + SEVEN_DAYS)
    return dict(zip(STATIONS, found, strict=True))


def skyfield_passes(station: GeodeticPosition):
    """Skyfield's rises, culminations and sets, paired into passes that lie wholly inside."""
    satrec = Satrec()
    omm.initialize(satrec, BALKAN_2_ELEMENT_SET)
    timescale = load.timescale()
    satellite = EarthSatellite.from_satrec(satrec, timescale)
    observer = wgs84.latlon(
        station.latitude_deg, station.longitude_deg, elevation_m=station.altitude_km * 1000
    )
    times, events = satellite.find_events(
        observer,
        timescale.from_datetime(EPOCH),
        timescale.from_datetime(EPOCH + SEVEN_DAYS),
        altitude_degrees=MASK_DEG,
    )
    passes, current = [], {}
    for when, event in zip(times.utc_datetime(), events, strict=True):
        if event == 0:
            current = {"aos": when}
        elif event == 1 and "aos" in current:
            current["max"] = when
            current["max_deg"] = (
                (satellite - observer).at(timescale.from_datetime(when)).altaz()[0].degrees
            )
        elif event == 2 and "max" in current:
            passes.append({**current, "los": when})
            current = {}
    return passes


@pytest.mark.parametrize("name", list(STATIONS))
def test_passes_agree_with_skyfield_for_7_days(seven_days_of_passes, name):
    ours = [found for found in seven_days_of_passes[name] if not found.cut_at_start]
    ours = [found for found in ours if not found.cut_at_end]
    reference = skyfield_passes(STATIONS[name])

    assert len(ours) == len(reference) > 0
    for found, expected in zip(ours, reference, strict=True):
        assert abs((found.aos - expected["aos"]).total_seconds()) < 2, found.aos
        assert abs((found.los - expected["los"]).total_seconds()) < 2, found.los
        assert abs((found.max_elevation_utc - expected["max"]).total_seconds()) < 2, found.aos
        assert found.max_elevation_deg == pytest.approx(expected["max_deg"], abs=0.01)


@pytest.mark.parametrize("name", ["plana", "svalbard", "dubbo"])
def test_the_spacecraft_is_above_the_mask_between_aos_and_los_and_below_it_just_outside(
    seven_days_of_passes, name
):
    station = STATIONS[name]
    for found in seven_days_of_passes[name][:10]:
        span = found.los - found.aos
        for fraction in (0.01, 0.25, 0.5, 0.75, 0.99):
            assert elevation(station, found.aos + span * fraction) > MASK_DEG
        assert elevation(station, found.aos - timedelta(seconds=1)) < MASK_DEG
        assert elevation(station, found.los + timedelta(seconds=1)) < MASK_DEG


def test_the_highest_point_is_higher_than_aos_and_los_and_between_them(seven_days_of_passes):
    for found in seven_days_of_passes["plana"]:
        assert found.aos < found.max_elevation_utc < found.los
        assert found.max_elevation_deg > MASK_DEG


def test_a_station_at_the_north_pole_sees_a_pass_on_every_orbit():
    pole = PassStation(GeodeticPosition(90, 0, 0), MASK_DEG)
    day = timedelta(days=1)

    (passes,) = find_passes(ORBIT, [pole], start=EPOCH, end=EPOCH + day)

    assert len(passes) == pytest.approx(day / ORBIT.period(), abs=1)


def test_with_a_mask_of_89_9_degrees_any_pass_found_lasts_under_5_s():
    for position in STATIONS.values():
        (passes,) = find_passes(
            ORBIT, [PassStation(position, 89.9)], start=EPOCH, end=EPOCH + SEVEN_DAYS
        )
        for found in passes:
            assert (found.los - found.aos).total_seconds() < 5


def test_a_pass_short_enough_to_fall_between_samples_is_found():
    # With samples 10 minutes apart, most passes rise and set between two samples.
    plana = PassStation(STATIONS["plana"], MASK_DEG)
    day = timedelta(days=1)

    (fine,) = find_passes(ORBIT, [plana], start=EPOCH, end=EPOCH + day)
    (coarse,) = find_passes(
        ORBIT, [plana], start=EPOCH, end=EPOCH + day, step=timedelta(minutes=10)
    )

    assert [p.aos for p in coarse] == pytest.approx([p.aos for p in fine], abs=timedelta(seconds=1))


def test_a_pass_in_progress_at_the_start_is_cut_there_and_marked(seven_days_of_passes):
    first = seven_days_of_passes["plana"][0]
    start = first.aos + (first.los - first.aos) / 2

    (passes,) = find_passes(
        ORBIT,
        [PassStation(STATIONS["plana"], MASK_DEG)],
        start=start,
        end=start + timedelta(hours=2),
    )

    assert passes[0].cut_at_start
    assert passes[0].aos == start
    assert abs((passes[0].los - first.los).total_seconds()) < 0.2
    assert not passes[0].cut_at_end
