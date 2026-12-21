"""BALKAN-2-SIM's temperatures: four lumped nodes heated by the Sun, the Earth and the electronics.

The solar array and the structure face space; the battery and the onboard computer sit inside and
conduct to the structure.
"""

import math
from dataclasses import dataclass

from thrax.pointing.law import ARRAYS_AXIS
from thrax.pointing.rotation import Vec3, dot, scale
from thrax.spacecraft_model.figures import ThermalModel, ThermalNode

STEFAN_BOLTZMANN = 5.670374419e-8
"""W/(m²·K⁴)."""
KELVIN = 273.15


@dataclass(frozen=True)
class Temperatures:
    """Each node's temperature in °C; room temperature unless given."""

    solar_array_c: float = 20.0
    structure_c: float = 20.0
    battery_c: float = 20.0
    onboard_computer_c: float = 20.0

    @classmethod
    def all_at(cls, celsius: float) -> Temperatures:
        """Every node at `celsius`."""
        return cls(celsius, celsius, celsius, celsius)


@dataclass(frozen=True)
class Node:
    """One node's figures, in SI units."""

    heat_capacity_j_per_k: float
    conductance_w_per_k: float
    area_m2: float
    absorptivity: float
    emissivity: float

    @classmethod
    def from_model(cls, node: ThermalNode) -> Node:
        """Take one node's figures from the spacecraft model file."""
        return cls(
            heat_capacity_j_per_k=node.mass_kg * node.specific_heat_j_per_kg_k,
            conductance_w_per_k=node.conductance_w_per_k,
            area_m2=node.area_m2,
            absorptivity=node.absorptivity,
            emissivity=node.emissivity,
        )


@dataclass(frozen=True)
class ThermalFigures:
    """The figures the thermal model runs on, from the spacecraft model file."""

    solar_array: Node
    structure: Node
    battery: Node
    onboard_computer: Node
    solar_constant_w_m2: float
    albedo: float
    earth_infrared_w_m2: float

    @classmethod
    def from_model(cls, model: ThermalModel) -> ThermalFigures:
        """Take the thermal figures from the spacecraft model file, without their Provenance."""
        return cls(
            solar_array=Node.from_model(model.solar_array),
            structure=Node.from_model(model.structure),
            battery=Node.from_model(model.battery),
            onboard_computer=Node.from_model(model.onboard_computer),
            solar_constant_w_m2=model.solar_constant_w_m2.value,
            albedo=model.albedo.value,
            earth_infrared_w_m2=model.earth_infrared_w_m2.value,
        )


@dataclass(frozen=True)
class Surroundings:
    """What the outside nodes see at one moment, in the body frame."""

    sun_direction: Vec3
    """A unit vector toward the Sun."""
    sunlit: bool
    nadir_direction: Vec3 | None
    """A unit vector toward the Earth's centre; None without an orbit, when no Earth is seen."""
    earth_ratio: float = 0.0
    """The Earth's radius over the distance to its centre."""
    sun_height: float = 0.0
    """The cosine of the Sun's angle from straight up at the point below, zero at night."""


@dataclass(frozen=True)
class Heating:
    """The electrical power at one moment, in W, where it turns into heat or leaves."""

    solar_input_w: float
    """Taken from the array's absorbed sunlight as electrical power."""
    onboard_computer_w: float
    heater_w: float
    rest_w: float
    """The rest of the bus load, which heats the structure."""


@dataclass(frozen=True)
class HeatFlows:
    """The net heat into each node, in W."""

    solar_array_w: float
    structure_w: float
    battery_w: float
    onboard_computer_w: float


def plate_view_factor(normal: Vec3, surroundings: Surroundings) -> float:
    """Return how much of a small flat face's view the Earth fills, exact at any tilt.

    While the face sees the whole Earth it is (R/r)² times the cosine to nadir. Tilted further,
    the face's own plane cuts the Earth's disc, and the part still in front of it counts: edge-on
    at 507 km it is 0.27. The closed form is the standard one from a differential element to a
    sphere.
    """
    if surroundings.nadir_direction is None:
        return 0.0
    ratio = surroundings.earth_ratio
    cosine = max(-1.0, min(1.0, dot(normal, surroundings.nadir_direction)))
    tilt, earth_radius = math.acos(cosine), math.asin(ratio)
    if tilt <= math.pi / 2 - earth_radius:
        return ratio**2 * cosine
    if tilt >= math.pi / 2 + earth_radius:
        return 0.0
    to_horizon = math.sqrt(1 / ratio**2 - 1)
    cut = -to_horizon / math.tan(tilt)
    across = math.sin(tilt) * math.sqrt(max(0.0, 1 - cut**2))
    disc = cosine * math.acos(max(-1.0, min(1.0, cut))) - to_horizon * across
    return (ratio**2 * disc + math.atan2(across, to_horizon)) / math.pi


def sphere_view_factor(surroundings: Surroundings) -> float:
    """Return the share of a sphere's view the Earth fills, (1 - √(1 - (R/r)²)) / 2."""
    if surroundings.nadir_direction is None:
        return 0.0
    return (1 - math.sqrt(1 - surroundings.earth_ratio**2)) / 2


def heat_flows(
    temperatures: Temperatures,
    figures: ThermalFigures,
    surroundings: Surroundings,
    heating: Heating,
) -> HeatFlows:
    """Return the net heat into each node at one moment.

    The array's two faces take the Sun by their cosine to it, and the Earth's infrared and
    albedo through a flat face's view factor; it loses the solar input it delivers. The
    structure takes the Sun on a quarter of its area whatever the attitude, as an average convex
    body does, and the Earth through a sphere's view factor; the array's shadow on it is left
    out. Both radiate to space. Every node conducts to the structure.
    """
    array, structure = figures.solar_array, figures.structure
    sun = figures.solar_constant_w_m2 if surroundings.sunlit else 0.0
    albedo = figures.solar_constant_w_m2 * figures.albedo * surroundings.sun_height

    def from_earth(node: Node, view_factor: float) -> float:
        # Kirchhoff: a surface absorbs infrared at its emissivity; albedo is sunlight.
        return (
            node.area_m2
            * view_factor
            * (node.emissivity * figures.earth_infrared_w_m2 + node.absorptivity * albedo)
        )

    array_k = temperatures.solar_array_c + KELVIN
    structure_k = temperatures.structure_c + KELVIN
    array_to_structure = array.conductance_w_per_k * (
        temperatures.solar_array_c - temperatures.structure_c
    )
    battery_to_structure = figures.battery.conductance_w_per_k * (
        temperatures.battery_c - temperatures.structure_c
    )
    computer_to_structure = figures.onboard_computer.conductance_w_per_k * (
        temperatures.onboard_computer_c - temperatures.structure_c
    )

    array_w = (
        sum(
            array.absorptivity
            * sun
            * array.area_m2
            * max(0.0, dot(face, surroundings.sun_direction))
            + from_earth(array, plate_view_factor(face, surroundings))
            for face in (ARRAYS_AXIS, scale(ARRAYS_AXIS, -1))
        )
        - heating.solar_input_w
        - array.emissivity * STEFAN_BOLTZMANN * 2 * array.area_m2 * array_k**4
        - array_to_structure
    )
    structure_w = (
        structure.absorptivity * sun * structure.area_m2 / 4
        + from_earth(structure, sphere_view_factor(surroundings))
        + heating.rest_w
        - structure.emissivity * STEFAN_BOLTZMANN * structure.area_m2 * structure_k**4
        + array_to_structure
        + battery_to_structure
        + computer_to_structure
    )
    return HeatFlows(
        solar_array_w=array_w,
        structure_w=structure_w,
        battery_w=heating.heater_w - battery_to_structure,
        onboard_computer_w=heating.onboard_computer_w - computer_to_structure,
    )


def step(
    temperatures: Temperatures,
    figures: ThermalFigures,
    surroundings: Surroundings,
    heating: Heating,
    *,
    seconds: float,
) -> Temperatures:
    """Return the temperatures `seconds` later, with the heat flows held: one explicit step.

    Stable while `seconds` is well under the fastest node's time constant, the onboard computer's
    135 s.
    """
    flows = heat_flows(temperatures, figures, surroundings, heating)
    return Temperatures(
        solar_array_c=temperatures.solar_array_c
        + flows.solar_array_w * seconds / figures.solar_array.heat_capacity_j_per_k,
        structure_c=temperatures.structure_c
        + flows.structure_w * seconds / figures.structure.heat_capacity_j_per_k,
        battery_c=temperatures.battery_c
        + flows.battery_w * seconds / figures.battery.heat_capacity_j_per_k,
        onboard_computer_c=temperatures.onboard_computer_c
        + flows.onboard_computer_w * seconds / figures.onboard_computer.heat_capacity_j_per_k,
    )
