import pytest

from thrax.astro.frames import geodetic_position, teme_to_earth_fixed
from thrax.astro.propagation import Orbit
from thrax.pointing.law import IMAGER_AXIS
from thrax.pointing.rotation import cross, from_axes, scale, to_inertial, unit
from thrax.sim.spacecraft import imager_sight
from thrax.sim.tests.recorded_orbit import RECORDED_ELEMENT_SET, RECORDED_EPOCH

STATE = Orbit(RECORDED_ELEMENT_SET).state_at(RECORDED_EPOCH)
POSITION = (STATE.position_km.x, STATE.position_km.y, STATE.position_km.z)
VELOCITY = (STATE.velocity_km_per_s.x, STATE.velocity_km_per_s.y, STATE.velocity_km_per_s.z)


def pointing(z):
    """The attitude with +Z along `z`, in TEME, and +X as near the velocity as it can go."""
    y = unit(cross(z, VELOCITY))
    return from_axes(cross(y, z), y, z)


def test_in_nadir_minus_z_meets_the_ground_under_the_spacecraft():
    up = unit(POSITION)
    q = pointing(up)
    assert to_inertial(q, IMAGER_AXIS) == pytest.approx(scale(up, -1))

    sight = imager_sight(STATE, q, RECORDED_EPOCH)

    under = geodetic_position(teme_to_earth_fixed(STATE.position_km, RECORDED_EPOCH))
    assert sight is not None
    assert sight.latitude_deg == pytest.approx(under.latitude_deg, abs=0.05)
    assert sight.longitude_deg == pytest.approx(under.longitude_deg, abs=0.1)
    assert sight.slant_range_km == pytest.approx(under.altitude_km, abs=3)


def test_with_minus_z_turned_away_from_the_earth_it_meets_nothing():
    assert imager_sight(STATE, pointing(scale(unit(POSITION), -1)), RECORDED_EPOCH) is None
