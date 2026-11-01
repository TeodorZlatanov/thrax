"""GSD and swath, and `docs/notes/ground-sample-distance.md`'s worked example from the code."""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import pytest

from thrax.astro.frames import (
    WGS84_EQUATORIAL_RADIUS_KM,
    GeodeticPosition,
    teme_state_to_earth_fixed,
)
from thrax.astro.ground_point import ground_point
from thrax.astro.image_geometry import (
    Optics,
    ground_sample,
    incidence_deg,
    slant_range_km,
    swath_km,
)
from thrax.astro.look_angles import earth_fixed_position, look_angles
from thrax.astro.off_nadir import off_nadir_deg
from thrax.astro.propagation import Orbit
from thrax.astro.vector import Vector
from thrax.spacecraft_model.figures import load_spacecraft_model

IMAGER = load_spacecraft_model().imager
OPTICS = Optics(
    focal_length_mm=IMAGER.focal_length_mm.value,
    pixel_pitch_um=IMAGER.pixel_pitch_um.value,
    pixels_across=int(IMAGER.pixels_across.value),
)
QUIET_DAY_ELEMENT_SET = json.loads(
    (
        Path(__file__).parents[4] / "operations/scenarios/element-sets/balkan-2-2026-10-29.json"
    ).read_text()
)["element_set"]
KATHMANDU = GeodeticPosition(latitude_deg=27.7172, longitude_deg=85.3240, altitude_km=0.0)
BEST_AT = datetime(2026, 10, 30, 4, 47, 41, tzinfo=UTC)
"""Kathmandu's Imaging Opportunity in the Quiet day Scenario: its best moment."""

PAPER_TOLERANCE = {"off_nadir_deg": 0.1, "along_m": 0.05, "across_m": 0.05, "swath_km": 0.1}
"""How close each of the hand-calculated answers must come to the code's."""
PAPER_ANSWERS: list[dict[str, float]] = []
"""The hand-calculated answers to the note's questions: off_nadir_deg, along_m, across_m, swath_km."""


def worked_example() -> dict[str, float]:
    """The note's answers from the code: the off-nadir angle from the orbit, then GSD and swath.

    The Earth's radius is Kathmandu's own distance from the centre, as the note takes it.
    """
    spacecraft = teme_state_to_earth_fixed(
        Orbit(QUIET_DAY_ELEMENT_SET).state_at(BEST_AT), BEST_AT
    ).position_km
    place = earth_fixed_position(KATHMANDU)
    radius = place.magnitude()
    altitude = spacecraft.magnitude() - radius
    eta = off_nadir_deg(spacecraft, place)
    sample = ground_sample(
        off_nadir_deg=eta, altitude_km=altitude, optics=OPTICS, earth_radius_km=radius
    )
    return {
        "off_nadir_deg": eta,
        "along_m": sample.along_m,
        "across_m": sample.across_m,
        "swath_km": swath_km(
            off_nadir_deg=eta, altitude_km=altitude, optics=OPTICS, earth_radius_km=radius
        ),
    }


def test_straight_down_the_gsd_and_swath_are_the_closed_form():
    sample = ground_sample(off_nadir_deg=0.0, altitude_km=510.0, optics=OPTICS)

    # 510 km times 5.5 µm over 580 mm, and that times the 4096 pixels.
    assert sample.along_m == pytest.approx(4.836, abs=0.001)
    assert sample.across_m == pytest.approx(sample.along_m)
    assert swath_km(off_nadir_deg=0.0, altitude_km=510.0, optics=OPTICS) == pytest.approx(
        510.0 * 4096 * 5.5e-6 / 0.58, abs=0.001
    )


def test_the_simulators_19_4_km_swath_is_the_nadir_swath_at_500_km():
    assert swath_km(off_nadir_deg=0.0, altitude_km=500.0, optics=OPTICS) == pytest.approx(
        19.42, abs=0.01
    )


def test_off_nadir_both_grow_across_the_tilt_faster():
    samples = [
        ground_sample(off_nadir_deg=eta, altitude_km=510.0, optics=OPTICS) for eta in (0, 15, 30)
    ]
    swaths = [swath_km(off_nadir_deg=eta, altitude_km=510.0, optics=OPTICS) for eta in (0, 15, 30)]

    assert samples[0].along_m < samples[1].along_m < samples[2].along_m
    assert all(each.across_m / each.along_m >= 1 for each in samples)
    assert samples[2].across_m / samples[2].along_m > samples[1].across_m / samples[1].along_m
    assert swaths == sorted(swaths)
    # At the 30° limit a pixel is 5.66 m by 6.73 m, and the swath 27.6 km.
    assert (samples[2].along_m, samples[2].across_m, swaths[2]) == pytest.approx(
        (5.66, 6.73, 27.55), abs=0.01
    )


def test_the_ground_sees_the_look_steeper_than_the_spacecraft_does():
    theta = incidence_deg(off_nadir_deg=20.0, altitude_km=510.0)

    assert theta > 20.0
    assert slant_range_km(off_nadir_deg=0.0, altitude_km=510.0) == pytest.approx(510.0)


def test_a_look_past_the_horizon_meets_no_ground():
    with pytest.raises(ValueError, match="misses the Earth"):
        ground_sample(off_nadir_deg=70.0, altitude_km=510.0, optics=OPTICS)


def test_the_worked_example_is_kathmandus_imaging_opportunity():
    answers = worked_example()

    assert answers == pytest.approx(
        {"off_nadir_deg": 12.13, "along_m": 4.92, "across_m": 5.05, "swath_km": 20.70}, abs=0.01
    )


def test_with_the_places_own_radius_the_sphere_matches_wgs_84_within_metres():
    spacecraft_state = teme_state_to_earth_fixed(
        Orbit(QUIET_DAY_ELEMENT_SET).state_at(BEST_AT), BEST_AT
    )
    spacecraft = spacecraft_state.position_km
    place = earth_fixed_position(KATHMANDU)
    radius = place.magnitude()
    eta = off_nadir_deg(spacecraft, place)

    sphere_range = slant_range_km(
        off_nadir_deg=eta, altitude_km=spacecraft.magnitude() - radius, earth_radius_km=radius
    )
    equator_range = slant_range_km(
        off_nadir_deg=eta, altitude_km=spacecraft.magnitude() - WGS84_EQUATORIAL_RADIUS_KM
    )
    wgs84_range = look_angles(KATHMANDU, spacecraft).range_km

    assert sphere_range == pytest.approx(wgs84_range, abs=0.01)
    # The equator's radius puts the ground 4.6 km too far out: the range comes 4.7 km short.
    assert wgs84_range - equator_range == pytest.approx(4.72, abs=0.01)
    assert worked_example()["swath_km"] == pytest.approx(wgs84_swath_km(spacecraft_state), abs=0.01)


def wgs84_swath_km(spacecraft_state) -> float:
    """The Simulator's own swath: where the line's two ends meet the WGS-84 ellipsoid, apart."""
    spacecraft = spacecraft_state.position_km
    place = earth_fixed_position(KATHMANDU)
    down = _unit((-spacecraft.x, -spacecraft.y, -spacecraft.z))
    sight = _unit((place.x - spacecraft.x, place.y - spacecraft.y, place.z - spacecraft.z))
    # The ends lie in the plane of the tilt, the half field either side of the sight.
    axis = _unit(_cross(down, sight))
    ends = []
    for side in (1, -1):
        look = _turned(sight, axis, side * math.radians(OPTICS.half_field_deg))
        point = ground_point(spacecraft_state, Vector(*look))
        assert point is not None
        end = earth_fixed_position(point.position)
        ends.append((end.x, end.y, end.z))
    return math.dist(*ends)


type Triple = tuple[float, float, float]


def _unit(v: Triple) -> Triple:
    size = math.sqrt(sum(each**2 for each in v))
    return (v[0] / size, v[1] / size, v[2] / size)


def _cross(a: Triple, b: Triple) -> Triple:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _turned(v: Triple, axis: Triple, angle: float) -> Triple:
    """Rodrigues' rotation of `v` by `angle` about the unit `axis`."""
    cosine, sine = math.cos(angle), math.sin(angle)
    across = _cross(axis, v)
    along = sum(a * b for a, b in zip(axis, v, strict=True)) * (1 - cosine)
    return (
        v[0] * cosine + across[0] * sine + axis[0] * along,
        v[1] * cosine + across[1] * sine + axis[1] * along,
        v[2] * cosine + across[2] * sine + axis[2] * along,
    )


@pytest.mark.parametrize("answers", PAPER_ANSWERS)
def test_the_hand_calculation_matches_the_code(answers):
    code = worked_example()

    for name, tolerance in PAPER_TOLERANCE.items():
        assert math.isclose(answers[name], code[name], abs_tol=tolerance), name
