"""`docs/notes/sband-data-volume.md`'s answers, worked from the code's own figures."""

import math
from datetime import UTC, datetime, timedelta

import pytest

from thrax.astro.frames import teme_state_to_earth_fixed
from thrax.astro.look_angles import earth_fixed_position, look_angles
from thrax.astro.passes import Pass, PassStation, find_passes
from thrax.astro.propagation import Orbit
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH
from thrax.ground_stations.catalogue import GroundStation, load_station_catalogue
from thrax.spacecraft_model.figures import load_spacecraft_model
from thrax.stations.emulator import SbandRadio

MODEL = load_spacecraft_model().sband
RADIO = SbandRadio(
    frequency_mhz=MODEL.frequency_mhz.value,
    power_dbm=MODEL.transmit_power_dbm.value,
    data_rate_bps=MODEL.data_rate_bps.value,
    boresight_gain_dbi=MODEL.antenna_gain_dbi.value,
    beamwidth_deg=MODEL.beamwidth_deg.value,
    losses_db=MODEL.polarisation_loss_db.value
    + MODEL.atmospheric_loss_db.value
    + MODEL.pointing_and_cable_loss_db.value,
    required_eb_n0_db=MODEL.required_eb_n0_db.value,
    implementation_loss_db=MODEL.implementation_loss_db.value,
)
STATIONS = {station.id: station for station in load_station_catalogue()}
ORBIT = Orbit(BALKAN_2_ELEMENT_SET)
MB_A_SECOND = 224 * 1000 / 1e6
"""224 Frames a second, 1000 octets of the file in each."""

PAPER_TOLERANCE_MB = 2.0
"""How close the hand-calculated answer must come to the code's."""
PAPER_ANSWERS: list[float] = []
"""The hand-calculated answers to part 4, the MB the Hartebeesthoek Pass carries."""


def pass_starting(station: GroundStation, aos: datetime) -> Pass:
    [passes] = find_passes(
        ORBIT,
        [PassStation(station.position(), station.elevation_mask.degrees)],
        start=EPOCH,
        end=EPOCH + timedelta(days=2),
    )
    return next(each for each in passes if abs(each.aos - aos) < timedelta(minutes=2))


def seconds_of(station: GroundStation, found: Pass) -> list[tuple[float, float, float]]:
    """Each second of the Pass in NADIR: its elevation, S-band margin and Frame loss."""
    assert station.sband_receive is not None
    ground = earth_fixed_position(station.position())
    seconds = []
    at = found.aos
    while at <= found.los:
        spacecraft = teme_state_to_earth_fixed(ORBIT.state_at(at), at).position_km
        angles = look_angles(station.position(), spacecraft)
        toward = (ground.x - spacecraft.x, ground.y - spacecraft.y, ground.z - spacecraft.z)
        down = (-spacecraft.x, -spacecraft.y, -spacecraft.z)
        cosine = sum(a * b for a, b in zip(toward, down, strict=True)) / (
            math.hypot(*toward) * math.hypot(*down)
        )
        budget = RADIO.budget(
            angles.range_km,
            math.degrees(math.acos(cosine)),
            station.sband_receive.g_over_t.db_per_k,
        )
        seconds.append((angles.elevation_deg, budget.link_margin_db, budget.frame_loss_probability))
        at += timedelta(seconds=1)
    return seconds


HARTEBEESTHOEK_PASS = datetime(2026, 10, 28, 20, 21, 4, tzinfo=UTC)
SVALBARD_PASS = datetime(2026, 10, 28, 7, 10, 6, tzinfo=UTC)


def closed_form_mb(seconds: list[tuple[float, float, float]]) -> float:
    return sum(1 for _, margin, _ in seconds if margin >= 0) * MB_A_SECOND


def frame_by_frame_mb(seconds: list[tuple[float, float, float]]) -> float:
    return sum(MB_A_SECOND * (1 - loss) for _, _, loss in seconds)


def test_the_hartebeesthoek_pass_is_550_s_and_its_worst_margin_is_6_3_db_at_5_degrees():
    found = pass_starting(STATIONS["hartebeesthoek"], HARTEBEESTHOEK_PASS)
    seconds = seconds_of(STATIONS["hartebeesthoek"], found)

    lowest = min(seconds, key=lambda second: second[1])
    assert (found.los - found.aos).total_seconds() == pytest.approx(549.5, abs=0.5)
    assert found.max_elevation_deg == pytest.approx(63.8, abs=0.1)
    assert lowest[0] == pytest.approx(5.0, abs=0.1)
    assert lowest[1] == pytest.approx(6.3, abs=0.05)


def test_every_second_counts_so_the_pass_carries_123_mb_frame_by_frame_too():
    seconds = seconds_of(
        STATIONS["hartebeesthoek"], pass_starting(STATIONS["hartebeesthoek"], HARTEBEESTHOEK_PASS)
    )

    assert closed_form_mb(seconds) == pytest.approx(123.2, abs=0.1)
    assert frame_by_frame_mb(seconds) == pytest.approx(closed_form_mb(seconds), abs=0.1)


def test_at_svalbard_frames_below_zero_margin_bring_10_percent_more_than_the_closed_form():
    seconds = seconds_of(STATIONS["svalbard"], pass_starting(STATIONS["svalbard"], SVALBARD_PASS))

    assert closed_form_mb(seconds) == pytest.approx(97.7, abs=0.1)
    assert frame_by_frame_mb(seconds) == pytest.approx(107.4, abs=0.1)


@pytest.mark.parametrize("megabytes", PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(megabytes):
    seconds = seconds_of(
        STATIONS["hartebeesthoek"], pass_starting(STATIONS["hartebeesthoek"], HARTEBEESTHOEK_PASS)
    )

    assert math.isclose(megabytes, closed_form_mb(seconds), abs_tol=PAPER_TOLERANCE_MB)
