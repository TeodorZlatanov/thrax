import pytest

from thrax.astro.orbital_period import semi_major_axis_from_mean_motion, two_body_period

# From the element set recorded in docs/notes/element-sets/balkan-2-2026-10-27T23-00-01.json.
BALKAN_2_MEAN_MOTION_REV_PER_DAY = 15.21270222


def test_a_500_km_circular_orbit_takes_about_94_point_6_minutes():
    earth_equatorial_radius_km = 6378.137

    period_s = two_body_period(semi_major_axis_km=earth_equatorial_radius_km + 500)

    assert period_s / 60 == pytest.approx(94.6, abs=0.05)


def test_balkan_2_mean_motion_gives_a_semi_major_axis_of_about_6880_km():
    semi_major_axis_km = semi_major_axis_from_mean_motion(
        mean_motion_rev_per_day=BALKAN_2_MEAN_MOTION_REV_PER_DAY
    )

    assert semi_major_axis_km == pytest.approx(6880.1, abs=0.1)


def test_balkan_2_two_body_period_is_one_day_divided_by_its_revolutions_per_day():
    semi_major_axis_km = semi_major_axis_from_mean_motion(
        mean_motion_rev_per_day=BALKAN_2_MEAN_MOTION_REV_PER_DAY
    )

    period_s = two_body_period(semi_major_axis_km=semi_major_axis_km)

    assert period_s == pytest.approx(86_400 / BALKAN_2_MEAN_MOTION_REV_PER_DAY, abs=0.001)
    assert period_s == pytest.approx(5679.5, abs=1)
