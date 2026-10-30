"""Earth's magnetic field as a tilted dipole, the field BALKAN-2-SIM's magnetorquers push against.

The dipole is IGRF-14's three degree-1 coefficients for 2026.0, the 2025 model moved on a year by
its secular variation. How far it is from the full IGRF is measured in
`docs/notes/wheel-momentum.md`.
"""

import math
from datetime import datetime

from thrax.astro.frames import greenwich_mean_sidereal_time
from thrax.astro.vector import Vector

IGRF_REFERENCE_RADIUS_KM = 6371.2

# IGRF-14 (IAGA, 2024), in nT: the 2025 coefficients plus one year of secular variation.
G10_NT = -29350.0 + 12.6
G11_NT = -1410.3 + 10.0
H11_NT = 4545.5 - 21.5


def dipole_field(position_km: Vector, utc: datetime) -> Vector:
    """Return the field in nT at a TEME position in km, as a TEME vector.

    In the Earth-fixed frame the dipole's moment points along (g11, h11, g10), and the field is
    (a/r)³ (3 (m·r̂) r̂ - m), with a the IGRF reference radius. The position is turned into the
    Earth-fixed frame and the field back by Greenwich mean sidereal time, as the orbit's frames are.
    """
    angle = greenwich_mean_sidereal_time(utc)
    cosine, sine = math.cos(angle), math.sin(angle)
    # The moment, turned from the Earth-fixed frame into TEME.
    moment = (cosine * G11_NT - sine * H11_NT, sine * G11_NT + cosine * H11_NT, G10_NT)
    radius = position_km.magnitude()
    unit = (position_km.x / radius, position_km.y / radius, position_km.z / radius)
    along = sum(m * u for m, u in zip(moment, unit, strict=True))
    scale = (IGRF_REFERENCE_RADIUS_KM / radius) ** 3
    return Vector(*(scale * (3 * along * u - m) for m, u in zip(moment, unit, strict=True)))
