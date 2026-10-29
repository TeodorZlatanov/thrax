"""How fast a station's range to the spacecraft changes, and the Doppler shift that causes."""

from thrax.astro.frames import EarthFixedState, GeodeticPosition
from thrax.astro.look_angles import earth_fixed_position

SPEED_OF_LIGHT_KM_PER_S = 299_792.458


def range_rate(station: GeodeticPosition, spacecraft: EarthFixedState) -> float:
    """Return the Range rate in km/s: negative while the spacecraft approaches the station.

    The station is at rest in the Earth-fixed frame, so the spacecraft's Earth-fixed velocity is
    the relative velocity; its part along the line of sight is the Range rate.
    """
    station_km = earth_fixed_position(station)
    dx = spacecraft.position_km.x - station_km.x
    dy = spacecraft.position_km.y - station_km.y
    dz = spacecraft.position_km.z - station_km.z
    velocity = spacecraft.velocity_km_per_s
    range_km = (dx**2 + dy**2 + dz**2) ** 0.5
    return (dx * velocity.x + dy * velocity.y + dz * velocity.z) / range_km


def doppler_shift(frequency_mhz: float, range_rate_km_per_s: float) -> float:
    """Return the Doppler shift in Hz: positive while the spacecraft approaches.

    First order only. The relativistic term left out is under 1 Hz at 401 MHz from low Earth orbit.
    """
    return -frequency_mhz * 1e6 * range_rate_km_per_s / SPEED_OF_LIGHT_KM_PER_S
