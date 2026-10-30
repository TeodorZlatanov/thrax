import math
from datetime import timedelta

import numpy as np
import ppigrf
import pytest

from thrax.astro.frames import teme_to_earth_fixed
from thrax.astro.magnetic_field import dipole_field
from thrax.astro.propagation import Orbit
from thrax.astro.tests.test_position import BALKAN_2_ELEMENT_SET, EPOCH
from thrax.astro.vector import Vector

ORBIT = Orbit(BALKAN_2_ELEMENT_SET)
# A day of BALKAN-2's orbit, every 10 minutes: every latitude it reaches, at many longitudes.
TIMES = [EPOCH + timedelta(minutes=10 * step) for step in range(144)]

# Measured over this day on 2026-10-30: the dipole is 14% off the full field's strength and 8.6°
# off its direction on average, and at worst 68% and 33°, where the higher degrees are strongest.
MEAN_STRENGTH_ERROR = 0.15
WORST_STRENGTH_ERROR = 0.70
MEAN_DIRECTION_ERROR_DEG = 10.0
WORST_DIRECTION_ERROR_DEG = 35.0


def igrf_field(position_km: Vector, utc, *, max_degree: int = 13) -> Vector:
    """IGRF-14's field from `ppigrf` up to `max_degree`, in nT, in the Earth-fixed frame."""
    earth_fixed = teme_to_earth_fixed(position_km, utc)
    radius = earth_fixed.magnitude()
    colatitude = math.degrees(math.acos(earth_fixed.z / radius))
    longitude = math.degrees(math.atan2(earth_fixed.y, earth_fixed.x))
    radial, south, east = (
        float(np.squeeze(component))
        for component in ppigrf.igrf_gc(
            radius, colatitude, longitude, utc.replace(tzinfo=None), max_degree=max_degree
        )
    )
    theta, phi = math.radians(colatitude), math.radians(longitude)
    r_hat = (math.sin(theta) * math.cos(phi), math.sin(theta) * math.sin(phi), math.cos(theta))
    theta_hat = (math.cos(theta) * math.cos(phi), math.cos(theta) * math.sin(phi), -math.sin(theta))
    phi_hat = (-math.sin(phi), math.cos(phi), 0.0)
    return Vector(
        *(
            radial * r + south * t + east * p
            for r, t, p in zip(r_hat, theta_hat, phi_hat, strict=True)
        )
    )


def angle_deg(a: Vector, b: Vector) -> float:
    cosine = (a.x * b.x + a.y * b.y + a.z * b.z) / (a.magnitude() * b.magnitude())
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


def strength_error(dipole: Vector, igrf: Vector) -> float:
    return abs(dipole.magnitude() - igrf.magnitude()) / igrf.magnitude()


def earth_fixed_dipole(utc) -> tuple[Vector, Vector]:
    position = ORBIT.state_at(utc).position_km
    return position, teme_to_earth_fixed(dipole_field(position, utc), utc)


def test_the_dipole_is_igrf_cut_at_degree_one():
    for utc in TIMES:
        position, dipole = earth_fixed_dipole(utc)
        igrf = igrf_field(position, utc, max_degree=1)

        # Only the date differs: 2026.0 against the moment itself, under a year's change.
        assert strength_error(dipole, igrf) < 0.002
        assert angle_deg(dipole, igrf) < 0.1


@pytest.fixture(scope="module")
def errors():
    """The dipole's strength and direction errors against the full IGRF along a day."""
    pairs = []
    for utc in TIMES:
        position, dipole = earth_fixed_dipole(utc)
        igrf = igrf_field(position, utc)
        pairs.append((strength_error(dipole, igrf), angle_deg(dipole, igrf)))
    return pairs


def test_the_dipole_is_within_the_measured_strength_of_the_full_igrf(errors):
    strength = [error for error, _ in errors]

    assert sum(strength) / len(strength) < MEAN_STRENGTH_ERROR
    assert max(strength) < WORST_STRENGTH_ERROR


def test_the_dipole_points_within_the_measured_angle_of_the_full_igrf(errors):
    direction = [angle for _, angle in errors]

    assert sum(direction) / len(direction) < MEAN_DIRECTION_ERROR_DEG
    assert max(direction) < WORST_DIRECTION_ERROR_DEG
