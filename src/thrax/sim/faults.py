"""Faults in a Scenario run's physics: what each one changes, and which are in force at a time.

Only the Scenario Simulator schedules Faults. They reach the physics through
`Spacecraft.take_faults`, and the radio through the Scenario Simulator's own links, neither of
which the Live Simulator uses. The Onboard Software never learns of them: it reports what it
switched, while the physics and the radio do what the Fault makes them do.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from thrax.sim.attitude import Actuators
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


class TransmitterFailed(BaseModel):
    """The transmitter sends nothing, whatever the Onboard Software switches."""

    kind: Literal["transmitter_failed"] = "transmitter_failed"


class ReceiverFailed(BaseModel):
    """The receiver hears nothing: no Command reaches the Onboard Software."""

    kind: Literal["receiver_failed"] = "receiver_failed"


class ClockJump(BaseModel):
    """The onboard clock jumps by `minutes` at the onset, once; clearing doesn't undo it."""

    kind: Literal["clock_jump"] = "clock_jump"
    minutes: Annotated[int, Field(ge=-1440, le=1440)] = 10

    @field_validator("minutes")
    @classmethod
    def _jumps(cls, minutes: int) -> int:
        if minutes == 0:
            raise ValueError("a jump of 0 minutes isn't one")
        return minutes


class WheelSeized(BaseModel):
    """A reaction wheel seizes: its momentum passes into the body, and it stays stopped."""

    kind: Literal["wheel_seized"] = "wheel_seized"
    wheel: Literal["X", "Y", "Z"] = "X"
    """X by default: its loss turns both the imager and the arrays away."""


type FaultSettings = Annotated[
    BatteryCellDegraded
    | ArrayStringLost
    | HeaterStuck
    | TransmitterFailed
    | ReceiverFailed
    | ClockJump
    | WheelSeized,
    Field(discriminator="kind"),
]


class ScheduledFault(BaseModel):
    """One Fault of a run: its id from `ops`, its settings, its onset and when it was cleared."""

    id: int
    fault: FaultSettings
    onset: AwareDatetime
    cleared_at: AwareDatetime | None = None


@dataclass(frozen=True)
class FaultEffects:
    """What the Faults in force change in the physics and the radio; the default changes nothing."""

    capacity_scale: float = 1.0
    output_scale: float = 1.0
    heater_stuck_on: bool | None = None
    transmitter_failed: bool = False
    receiver_failed: bool = False
    seized_wheel: int | None = None
    """The axis, 0 for X to 2 for Z, of the reaction wheel that is seized, if one is."""

    def figures(self, figures: PowerFigures) -> PowerFigures:
        """Return `figures` with the battery and the array as the Faults leave them."""
        if self.capacity_scale == 1.0 and self.output_scale == 1.0:
            return figures
        return replace(
            figures,
            battery_capacity_wh=figures.battery_capacity_wh * self.capacity_scale,
            solar_generation_w=figures.solar_generation_w * self.output_scale,
        )

    def actuators(self, actuators: Actuators) -> Actuators:
        """Return the actuators as the physics follows them: a seized wheel turns nothing."""
        if self.seized_wheel is None:
            return actuators
        torque = list(actuators.wheel_torque_nm)
        torque[self.seized_wheel] = 0.0
        return replace(actuators, wheel_torque_nm=(torque[0], torque[1], torque[2]))

    def loads(self, loads: Loads) -> Loads:
        """Return the switches as the physics follows them: a stuck heater overrides its own."""
        if self.heater_stuck_on is None:
            return loads
        return replace(loads, heater_on=self.heater_stuck_on)


def in_force(faults: Iterable[ScheduledFault], at: datetime) -> FaultEffects:
    """Return the physics' changes at `at`: a later onset of a kind replaces an earlier one."""
    active = sorted(
        (
            each
            for each in faults
            if each.onset <= at and (each.cleared_at is None or each.cleared_at > at)
        ),
        key=lambda each: each.onset,
    )
    changes = FaultEffects()
    for each in active:
        match each.fault:
            case BatteryCellDegraded(capacity_lost=lost):
                changes = replace(changes, capacity_scale=1 - lost)
            case ArrayStringLost(output_lost=lost):
                changes = replace(changes, output_scale=1 - lost)
            case HeaterStuck(state=state):
                changes = replace(changes, heater_stuck_on=state == "ON")
            case TransmitterFailed():
                changes = replace(changes, transmitter_failed=True)
            case ReceiverFailed():
                changes = replace(changes, receiver_failed=True)
            case WheelSeized(wheel=wheel):
                changes = replace(changes, seized_wheel="XYZ".index(wheel))
    return changes
