"""The Faults a Scenario run can have, as `ops` checks them before the Simulator takes them.

They mirror the Scenario Simulator's own (services never import each other): the kinds, their
settings, their defaults and their ranges. The Simulator checks them again on arrival.
"""

from functools import cache
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from thrax.ground_stations.catalogue import load_station_catalogue

type Fraction = Annotated[float, Field(ge=0, le=1)]


class _Fault(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BatteryCellDegraded(_Fault):
    """A cell lost: the battery's capacity, and the energy in it, fall by `capacity_lost`."""

    kind: Literal["battery_cell_degraded"] = "battery_cell_degraded"
    capacity_lost: Fraction = 0.25


class ArrayStringLost(_Fault):
    """A string of cells lost: the array's output falls by `output_lost`."""

    kind: Literal["array_string_lost"] = "array_string_lost"
    output_lost: Fraction = 1 / 3


class HeaterStuck(_Fault):
    """The battery heater stuck ON or OFF, whatever the Onboard Software switches."""

    kind: Literal["heater_stuck"] = "heater_stuck"
    state: Literal["ON", "OFF"]


class TransmitterFailed(_Fault):
    """The transmitter sends nothing, whatever the Onboard Software switches."""

    kind: Literal["transmitter_failed"] = "transmitter_failed"


class ReceiverFailed(_Fault):
    """The receiver hears nothing: no Command reaches the Onboard Software."""

    kind: Literal["receiver_failed"] = "receiver_failed"


class ClockJump(_Fault):
    """The onboard clock jumps by `minutes` at the onset, once; clearing doesn't undo it."""

    kind: Literal["clock_jump"] = "clock_jump"
    minutes: Annotated[int, Field(ge=-1440, le=1440)] = 10

    @field_validator("minutes")
    @classmethod
    def _jumps(cls, minutes: int) -> int:
        if minutes == 0:
            raise ValueError("a jump of 0 minutes isn't one")
        return minutes


@cache
def station_ids() -> frozenset[str]:
    """The catalogue's station ids, read once."""
    return frozenset(station.id for station in load_station_catalogue())


class StationOutage(_Fault):
    """One station Offline for `hours` from its onset; it comes back by itself."""

    kind: Literal["station_outage"] = "station_outage"
    station: str
    hours: Annotated[float, Field(gt=0, le=48)] = 6

    @field_validator("station")
    @classmethod
    def _in_the_catalogue(cls, station: str) -> str:
        if station not in station_ids():
            raise ValueError(f"there is no station {station} in the catalogue")
        return station


class WheelSeized(_Fault):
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
    | StationOutage
    | WheelSeized,
    Field(discriminator="kind"),
]
"""One Fault and its settings, told apart by `kind`."""

FAULT_KINDS = (
    "battery_cell_degraded",
    "array_string_lost",
    "heater_stuck",
    "transmitter_failed",
    "receiver_failed",
    "clock_jump",
    "station_outage",
    "wheel_seized",
)

GROUND_KINDS = frozenset({"station_outage"})
"""The kinds the Scenario's Ground Station Emulator takes; the Simulator takes the rest."""
"""Every kind of F37's eight, as a Scenario file names them."""
