"""Faults in a Scenario run's physics: what each one changes, and which are in force at a time.

Only the Scenario Simulator schedules Faults. They reach the physics through
`Spacecraft.take_faults`, which the Live Simulator never calls, and the Onboard Software never
learns of them: it reports what it switched, while the physics does what the Fault makes it do.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field

from thrax.sim.power import Loads, PowerFigures

type Fraction = Annotated[float, Field(ge=0, le=1)]


class BatteryCellDegraded(BaseModel):
    """A cell lost: the battery's capacity, and the energy in it, fall by `capacity_lost`."""

    kind: Literal["battery_cell_degraded"] = "battery_cell_degraded"
    capacity_lost: Fraction = 0.25


class ArrayStringLost(BaseModel):
    """A string of cells lost: the array's output falls by `output_lost`."""

    kind: Literal["array_string_lost"] = "array_string_lost"
    output_lost: Fraction = 1 / 3


class HeaterStuck(BaseModel):
    """The battery heater stuck ON or OFF, whatever the Onboard Software switches."""

    kind: Literal["heater_stuck"] = "heater_stuck"
    state: Literal["ON", "OFF"]


type FaultSettings = Annotated[
    BatteryCellDegraded | ArrayStringLost | HeaterStuck, Field(discriminator="kind")
]


class ScheduledFault(BaseModel):
    """One Fault of a run: its id from `ops`, its settings, its onset and when it was cleared."""

    id: int
    fault: FaultSettings
    onset: AwareDatetime
    cleared_at: AwareDatetime | None = None


@dataclass(frozen=True)
class PhysicsFaults:
    """What the Faults in force change in the physics; the default changes nothing."""

    capacity_scale: float = 1.0
    output_scale: float = 1.0
    heater_stuck_on: bool | None = None

    def figures(self, figures: PowerFigures) -> PowerFigures:
        """Return `figures` with the battery and the array as the Faults leave them."""
        if self.capacity_scale == 1.0 and self.output_scale == 1.0:
            return figures
        return replace(
            figures,
            battery_capacity_wh=figures.battery_capacity_wh * self.capacity_scale,
            solar_generation_w=figures.solar_generation_w * self.output_scale,
        )

    def loads(self, loads: Loads) -> Loads:
        """Return the switches as the physics follows them: a stuck heater overrides its own."""
        if self.heater_stuck_on is None:
            return loads
        return replace(loads, heater_on=self.heater_stuck_on)


def in_force(faults: Iterable[ScheduledFault], at: datetime) -> PhysicsFaults:
    """Return the physics' changes at `at`: a later onset of a kind replaces an earlier one."""
    active = sorted(
        (
            each
            for each in faults
            if each.onset <= at and (each.cleared_at is None or each.cleared_at > at)
        ),
        key=lambda each: each.onset,
    )
    changes = PhysicsFaults()
    for each in active:
        match each.fault:
            case BatteryCellDegraded(capacity_lost=lost):
                changes = replace(changes, capacity_scale=1 - lost)
            case ArrayStringLost(output_lost=lost):
                changes = replace(changes, output_scale=1 - lost)
            case HeaterStuck(state=state):
                changes = replace(changes, heater_stuck_on=state == "ON")
    return changes
