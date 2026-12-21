"""A packet's quaternion turned into where the spacecraft points, as a worked example."""

import math
from datetime import UTC, datetime

import pytest

from thrax.astro.sun import sun_position
from thrax.pointing.law import ARRAYS_AXIS, IMAGER_AXIS
from thrax.pointing.rotation import Vec3, angle_between, conjugate, to_inertial, unit

PACKET_TIME = datetime(2026, 12, 21, 9, 46, 30, 108000, tzinfo=UTC)
ATTITUDE = (-0.2857, -0.6049, -0.5564, 0.4929)
"""The packet's quaternion to four decimals, as S3 shows it; the spacecraft was in NADIR."""
SUN_ANGLE_DEG = 74.19
POINT_ERR_DEG = 0.13
TOWARDS_THE_EARTH = (0.2804, 0.8939, 0.3498)
"""From the spacecraft's position at the packet's true time; its clock was 52 s ahead."""

PAPER_TOLERANCE_DEG = 0.1
"""How close the hand-calculated answer must come to the code's."""
PAPER_ANSWERS: list[float] = []
"""Independent hand calculations of the arrays' angle to the Sun, in degrees."""


def towards_the_sun() -> Vec3:
    sun = sun_position(PACKET_TIME)
    return unit((sun.x, sun.y, sun.z))


def sun_angle_deg() -> float:
    return math.degrees(angle_between(to_inertial(ATTITUDE, ARRAYS_AXIS), towards_the_sun()))


def test_the_arrays_point_where_the_hand_sums_say():
    w, x, y, z = ATTITUDE
    by_hand = (2 * (x * y - w * z), 1 - 2 * (x**2 + z**2), 2 * (y * z + w * x))

    assert sum(part**2 for part in ATTITUDE) == pytest.approx(1, abs=1e-4)
    assert by_hand == pytest.approx((0.9548, -0.2177, -0.2029), abs=5e-5)
    assert to_inertial(ATTITUDE, ARRAYS_AXIS) == pytest.approx(by_hand, abs=1e-4)


def test_the_angle_to_the_sun_is_the_one_the_same_packet_gives():
    assert towards_the_sun() == pytest.approx((-0.0082, -0.9175, -0.3977), abs=5e-5)
    assert sun_angle_deg() == pytest.approx(SUN_ANGLE_DEG, abs=0.01)


def test_the_imager_points_at_the_earth_within_the_packets_pointing_error():
    imager = to_inertial(ATTITUDE, IMAGER_AXIS)

    assert imager == pytest.approx((0.2784, 0.8941, 0.3510), abs=1e-4)
    off_deg = math.degrees(angle_between(imager, TOWARDS_THE_EARTH))
    assert off_deg == pytest.approx(POINT_ERR_DEG, abs=0.01)


def test_the_quaternion_read_the_wrong_way_round_disagrees_with_the_packets_sun_angle():
    wrong = to_inertial(conjugate(ATTITUDE), ARRAYS_AXIS)

    assert math.degrees(angle_between(wrong, towards_the_sun())) == pytest.approx(56.5, abs=0.05)


@pytest.mark.parametrize("degrees", PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(degrees):
    assert math.isclose(degrees, sun_angle_deg(), abs_tol=PAPER_TOLERANCE_DEG)
