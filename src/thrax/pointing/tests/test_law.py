"""The pointing law on its own: which way each mode turns the body, for any Sun and any orbit."""

import math
import random

import pytest

from thrax.pointing.law import (
    ARRAYS_AXIS,
    IMAGER_AXIS,
    SLEW_RATE_RAD_S,
    AdcsMode,
    nadir_rate_rad_s,
    target_axes,
)
from thrax.pointing.rotation import (
    Vec3,
    add,
    angle_between,
    axis_angle,
    cross,
    dot,
    from_axes,
    norm,
    scale,
    to_body,
    to_inertial,
    unit,
)

ORBIT_RATE = 2 * math.pi / 5680


def direction(draw: random.Random) -> Vec3:
    return unit((draw.gauss(0, 1), draw.gauss(0, 1), draw.gauss(0, 1)))


def skies(count: int = 40) -> list[tuple[Vec3, Vec3, Vec3]]:
    """Suns, nadirs and velocities on circular orbits turned every way, always the same ones."""
    draw = random.Random(41)
    found = []
    for _ in range(count):
        up, sun = direction(draw), direction(draw)
        found.append((sun, scale(up, -1), unit(cross(direction(draw), up))))
    return found


def turned(axis: Vec3, vector: Vec3, angle_rad: float) -> Vec3:
    return to_inertial(axis_angle(axis, angle_rad), vector)


@pytest.mark.parametrize("along_track", [False, True])
@pytest.mark.parametrize("mode", [AdcsMode.SUN, AdcsMode.NADIR, AdcsMode.TARGET])
def test_the_axes_are_square_to_one_another_and_right_handed(mode, along_track):
    for sun, nadir, velocity in skies():
        axes = target_axes(mode, sun, nadir, velocity, along_track=along_track)
        assert axes is not None
        x, y, z = axes
        assert [norm(each) for each in axes] == pytest.approx([1.0] * 3)
        assert [dot(x, y), dot(y, z), dot(z, x)] == pytest.approx([0.0] * 3, abs=1e-12)
        assert cross(x, y) == pytest.approx(z)


def test_the_arrays_stand_at_the_side_of_the_imager():
    assert dot(ARRAYS_AXIS, IMAGER_AXIS) == 0


def test_sun_puts_the_arrays_on_the_sun():
    for sun, nadir, velocity in skies():
        axes = target_axes(AdcsMode.SUN, sun, nadir, velocity)
        assert axes is not None

        assert to_inertial(from_axes(*axes), ARRAYS_AXIS) == pytest.approx(sun)


def test_nadir_puts_the_imager_on_the_earth_and_no_turn_brings_the_arrays_nearer_the_sun():
    for sun, nadir, velocity in skies():
        axes = target_axes(AdcsMode.NADIR, sun, nadir, velocity)
        assert axes is not None
        q = from_axes(*axes)
        arrays = to_inertial(q, ARRAYS_AXIS)

        assert to_inertial(q, IMAGER_AXIS) == pytest.approx(nadir)
        others = [turned(nadir, arrays, math.radians(degrees)) for degrees in range(1, 360)]
        assert angle_between(arrays, sun) <= min(angle_between(each, sun) for each in others)


def test_along_the_track_the_imagers_line_lies_across_the_travel_with_the_arrays_sunward():
    for sun, nadir, velocity in skies():
        axes = target_axes(AdcsMode.NADIR, sun, nadir, velocity, along_track=True)
        assert axes is not None
        x, y, z = axes
        orbit_normal = cross(velocity, nadir)

        assert z == pytest.approx(scale(nadir, -1))
        assert abs(dot(x, velocity)) == pytest.approx(1.0)
        # The Sun's side of the orbit's plane, so it never changes within an orbit.
        assert dot(y, orbit_normal) * dot(sun, orbit_normal) >= 0


def test_turning_along_the_track_never_takes_more_than_a_quarter_turn():
    for sun, nadir, velocity in skies():
        following = target_axes(AdcsMode.NADIR, sun, nadir, velocity)
        along = target_axes(AdcsMode.NADIR, sun, nadir, velocity, along_track=True)
        assert following is not None and along is not None

        assert angle_between(following[1], along[1]) <= math.pi / 2 + 1e-12


def test_target_looks_at_its_place_along_the_track():
    for sun, nadir, velocity in skies():
        ahead = unit(add(nadir, scale(velocity, 0.5)))
        axes = target_axes(AdcsMode.TARGET, sun, nadir, velocity, ahead)
        assert axes is not None
        x, _, z = axes
        orbit_normal = cross(velocity, nadir)

        assert z == pytest.approx(scale(ahead, -1))
        # Its line stays level across the travel while the imager looks ahead of it.
        assert dot(x, orbit_normal) == pytest.approx(0.0, abs=1e-12)


def test_target_without_its_place_in_sight_is_nadir():
    for sun, nadir, velocity in skies():
        assert target_axes(AdcsMode.TARGET, sun, nadir, velocity) == target_axes(
            AdcsMode.NADIR, sun, nadir, velocity
        )


def test_detumble_points_nothing_and_nadir_needs_an_orbit():
    sun, nadir, velocity = skies(1)[0]

    assert target_axes(AdcsMode.DETUMBLE, sun, nadir, velocity) is None
    assert target_axes(AdcsMode.NADIR, sun, None, None) is None


@pytest.mark.parametrize("along_track", [False, True])
def test_the_nadir_rate_carries_the_attitude_on_to_where_the_law_points_next(along_track):
    step_s = 0.01
    for sun, nadir, velocity in skies():
        axes = target_axes(AdcsMode.NADIR, sun, nadir, velocity, along_track=along_track)
        assert axes is not None
        q = from_axes(*axes)
        rate = nadir_rate_rad_s(sun, nadir, velocity, ORBIT_RATE, along_track=along_track)
        normal, turn = cross(velocity, nadir), ORBIT_RATE * step_s
        later = target_axes(
            AdcsMode.NADIR,
            sun,
            turned(normal, nadir, turn),
            turned(normal, velocity, turn),
            along_track=along_track,
        )
        assert later is not None

        for body, now, then in zip(((1, 0, 0), (0, 1, 0), (0, 0, 1)), axes, later, strict=True):
            moved = add(now, scale(cross(rate, now), step_s))
            assert to_body(q, moved) == pytest.approx(to_body(q, then), abs=1e-7), body


def test_with_the_sun_overhead_the_nadir_rate_is_held_to_the_slew_rate():
    up, velocity = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)
    # The Sun a thousandth of a radian off straight up: following it would take 63 °/s.
    sun = unit((1.0, 0.0, 1e-3))

    rate = nadir_rate_rad_s(sun, scale(up, -1), velocity, ORBIT_RATE)

    assert abs(dot(rate, up)) == pytest.approx(SLEW_RATE_RAD_S)
    assert norm(rate) == pytest.approx(math.hypot(SLEW_RATE_RAD_S, ORBIT_RATE))
