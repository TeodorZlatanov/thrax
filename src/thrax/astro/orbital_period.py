"""The two-body orbital period, the hand-checkable model of how long one orbit takes."""

import math

WGS84_GRAVITATIONAL_PARAMETER_KM3_PER_S2 = 398_600.4418
"""Earth's GM in km³/s², the WGS-84 value."""


def two_body_period(*, semi_major_axis_km: float) -> float:
    """Return the period in seconds of a two-body orbit, by Kepler's third law.

    It ignores Earth's oblateness and drag, so it differs from the SGP4 orbit by seconds.
    """
    return 2 * math.pi * math.sqrt(semi_major_axis_km**3 / WGS84_GRAVITATIONAL_PARAMETER_KM3_PER_S2)


def semi_major_axis_from_mean_motion(*, mean_motion_rev_per_day: float) -> float:
    """Return the semi-major axis in km of a two-body orbit with this mean motion.

    Element sets publish the mean motion, not the semi-major axis, so this is where a hand
    calculation of the period starts.
    """
    mean_motion_rad_per_s = mean_motion_rev_per_day * 2 * math.pi / 86_400
    return (WGS84_GRAVITATIONAL_PARAMETER_KM3_PER_S2 / mean_motion_rad_per_s**2) ** (1 / 3)
