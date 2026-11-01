"""How sharp an Image is and how wide it reaches: its GSD and swath, from altitude and off nadir.

The Earth is a sphere here, as in `docs/notes/ground-sample-distance.md`. Giving it the radius at
the place, not the equator's, brings the slant range within 0.1 km of the WGS-84 one.
"""

import math
from dataclasses import dataclass

from thrax.astro.frames import WGS84_EQUATORIAL_RADIUS_KM


@dataclass(frozen=True)
class Optics:
    """The imager's lens and detector line."""

    focal_length_mm: float
    pixel_pitch_um: float
    pixels_across: int

    @property
    def pixel_angle_rad(self) -> float:
        """The angle one pixel sees, its instantaneous field of view: pitch over focal length."""
        return self.pixel_pitch_um * 1e-6 / (self.focal_length_mm * 1e-3)

    @property
    def half_field_deg(self) -> float:
        """Half the angle the whole line sees, from the middle to either end."""
        half_line_m = self.pixels_across * self.pixel_pitch_um * 1e-6 / 2
        return math.degrees(math.atan(half_line_m / (self.focal_length_mm * 1e-3)))


@dataclass(frozen=True)
class GroundSample:
    """One pixel's footprint on the ground, in metres."""

    along_m: float
    """At right angles to the tilt: the slant range times the pixel's angle."""
    across_m: float
    """Along the tilt, stretched by the ground's slope to the line of sight."""


def incidence_deg(
    *, off_nadir_deg: float, altitude_km: float, earth_radius_km: float = WGS84_EQUATORIAL_RADIUS_KM
) -> float:
    """Return the angle at the ground between the line of sight and the local vertical.

    The law of sines in the triangle of the Earth's centre, the spacecraft and the place gives
    sin θ = (R + h) sin η / R; θ exceeds η by the angle the place is round the Earth. Raises
    ValueError when a look that far off nadir misses the Earth.
    """
    sine = (earth_radius_km + altitude_km) / earth_radius_km * math.sin(math.radians(off_nadir_deg))
    if not -1 <= sine <= 1:
        raise ValueError(f"At {altitude_km} km a look {off_nadir_deg}° off nadir misses the Earth")
    return math.degrees(math.asin(sine))


def slant_range_km(
    *, off_nadir_deg: float, altitude_km: float, earth_radius_km: float = WGS84_EQUATORIAL_RADIUS_KM
) -> float:
    """Return the distance from the spacecraft to where a look `off_nadir_deg` meets the ground.

    It is the nearer root of the law of cosines in the same triangle:
    (R + h) cos η - √(R² - (R + h)² sin² η), which is h straight down.
    """
    orbit_km = earth_radius_km + altitude_km
    eta = math.radians(off_nadir_deg)
    under_root = earth_radius_km**2 - (orbit_km * math.sin(eta)) ** 2
    if under_root < 0:
        raise ValueError(f"At {altitude_km} km a look {off_nadir_deg}° off nadir misses the Earth")
    return orbit_km * math.cos(eta) - math.sqrt(under_root)


def ground_sample(
    *,
    off_nadir_deg: float,
    altitude_km: float,
    optics: Optics,
    earth_radius_km: float = WGS84_EQUATORIAL_RADIUS_KM,
) -> GroundSample:
    """Return the GSD along and across the tilt, for a look `off_nadir_deg` from `altitude_km`."""
    along_m = (
        optics.pixel_angle_rad
        * 1000
        * slant_range_km(
            off_nadir_deg=off_nadir_deg, altitude_km=altitude_km, earth_radius_km=earth_radius_km
        )
    )
    theta = math.radians(
        incidence_deg(
            off_nadir_deg=off_nadir_deg, altitude_km=altitude_km, earth_radius_km=earth_radius_km
        )
    )
    return GroundSample(along_m=along_m, across_m=along_m / math.cos(theta))


def swath_km(
    *,
    off_nadir_deg: float,
    altitude_km: float,
    optics: Optics,
    earth_radius_km: float = WGS84_EQUATORIAL_RADIUS_KM,
) -> float:
    """Return the ground the line covers, end to end, tilted `off_nadir_deg` across it.

    Each end looks the half field further and nearer; the swath is the arc between where they
    meet the ground, R times the difference of their angles round the Earth.
    """

    def round_the_earth_rad(look_deg: float) -> float:
        theta = incidence_deg(
            off_nadir_deg=look_deg, altitude_km=altitude_km, earth_radius_km=earth_radius_km
        )
        return math.radians(theta - look_deg)

    far = round_the_earth_rad(off_nadir_deg + optics.half_field_deg)
    near = round_the_earth_rad(off_nadir_deg - optics.half_field_deg)
    return earth_radius_km * (far - near)
