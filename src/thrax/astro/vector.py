"""A three-component vector, the shape every position and velocity in `astro` takes."""

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Vector:
    """A Cartesian vector; the frame and unit belong to whoever holds it."""

    x: float
    y: float
    z: float

    def magnitude(self) -> float:
        """Return the vector's length, in the vector's own unit."""
        return math.sqrt(self.x**2 + self.y**2 + self.z**2)
