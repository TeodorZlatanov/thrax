"""The fleet's file (D38): every spacecraft Thrax flies or has flown, and what each one is given.

Only Flight Dynamics writes it. The other services read it, or ask Flight Dynamics for it.
"""

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from thrax.made_by import MadeBy
from thrax.spacecraft_model.figures import ModelName

FLEET_FILE_NAME = "fleet.json"

BALKAN_2 = 69024
"""BALKAN-2-SIM's catalogue number. It always flies: Scenarios fly its model."""
BALKAN_1 = 62611

MOST_FLYING = 8
"""How many spacecraft fly at once at most: what was tried on one computer, and a colour each."""
MOST_EVER = 17
"""Every spacecraft keeps its slot for good, and yamcs.yaml gives a file bucket to this many."""

FIRST_SPACECRAFT_ID = 0x0B2
"""Thrax assumption: the real satellites' CCSDS spacecraft IDs aren't published."""
PORTS_FROM = 11_000
PORTS_PER_SLOT = 10

logger = logging.getLogger(__name__)

type Colour = Literal["white", "pink", "teal", "lime", "indigo", "sand", "copper", "olive"]
"""A spacecraft colour from the design brief; none of them means a status."""

type Priority = Literal["HIGH", "NORMAL", "LOW"]
"""How much a spacecraft's Passes weigh when another wants the same station."""

type SpacecraftName = Annotated[str, Field(pattern=r"^[A-Z0-9][A-Z0-9 -]{0,23}-SIM$")]
"""A name ends in -SIM, so simulated state is never mistaken for the real satellite's."""


class Ports(BaseModel):
    """The UDP ports one spacecraft's Frames travel on, between the services and Yamcs."""

    model_config = ConfigDict(frozen=True)

    yamcs_frames: int
    yamcs_sband: int
    stations_frames: int
    stations_sband: int
    stations_commands: int
    simulator_commands: int


class FleetSpacecraft(BaseModel):
    """One spacecraft of the fleet."""

    model_config = ConfigDict(frozen=True)

    norad_id: Annotated[int, Field(ge=1, le=999_999_999)]
    """The Real Counterpart's catalogue number, which names the spacecraft everywhere."""
    name: SpacecraftName
    colour: Colour
    model: ModelName
    has_imager: bool = True
    """Whether it carries its model's imager. One that doesn't refuses every imager Command."""
    slot: Annotated[int, Field(ge=0, lt=MOST_EVER)]
    """Its place in the order of adding, never given to another; its ports and ID follow from it."""
    added_at: AwareDatetime
    added_by: MadeBy | None = None
    retired_at: AwareDatetime | None = None
    retired_by: MadeBy | None = None
    automatic_passes: bool = True
    """Whether the ground sends PING and DUMP at each of its Passes, so nobody has to.

    Left out, it is on for every spacecraft but BALKAN-2-SIM, which is flown by hand.
    """
    automatic_passes_turned_at: AwareDatetime | None = None
    """When the Operator last turned the switch; None while it keeps its first setting."""
    automatic_passes_turned_by: MadeBy | None = None
    priority: Priority = "NORMAL"
    priority_set_at: AwareDatetime | None = None
    """When the Operator last changed the priority; None while it is the first one."""
    priority_set_by: MadeBy | None = None

    @model_validator(mode="before")
    @classmethod
    def _automatic_unless_balkan_2(cls, values: Any) -> Any:
        """Give a spacecraft without the setting its default: by hand for BALKAN-2-SIM only.

        A file written before the switch existed has none.
        """
        if isinstance(values, dict) and "automatic_passes" not in values:
            return {**values, "automatic_passes": values.get("slot") != 0}
        return values

    @property
    def spacecraft_id(self) -> int:
        """The CCSDS spacecraft ID its Frames carry both ways."""
        return FIRST_SPACECRAFT_ID + self.slot

    @property
    def ports(self) -> Ports:
        """Its UDP ports; BALKAN-2-SIM's are those yamcs.thrax.yaml names."""
        if self.slot == 0:
            return Ports(
                yamcs_frames=10015,
                yamcs_sband=10030,
                stations_frames=10016,
                stations_sband=10034,
                stations_commands=10018,
                simulator_commands=10020,
            )
        first = PORTS_FROM + self.slot * PORTS_PER_SLOT
        return Ports(
            yamcs_frames=first,
            yamcs_sband=first + 1,
            stations_frames=first + 2,
            stations_sband=first + 3,
            stations_commands=first + 4,
            simulator_commands=first + 5,
        )

    @property
    def yamcs_instance(self) -> str:
        """Its own Yamcs instance: its archive, queue, alarms and limits."""
        return "thrax" if self.slot == 0 else f"thrax-{self.norad_id}"

    @property
    def mission(self) -> str:
        """What its records are kept under in the ops service, beside a Scenario run's id."""
        return "live" if self.slot == 0 else f"live-{self.norad_id}"

    def folder_in(self, state: Path) -> Path:
        """Return its own folder in a service's state folder; BALKAN-2-SIM's is the folder itself.

        A service that flew only BALKAN-2-SIM kept its files there, and they stay readable.
        """
        return state if self.slot == 0 else state / str(self.norad_id)


type Fleet = list[FleetSpacecraft]

_FLEET = TypeAdapter(Fleet)


def first_fleet(now: datetime) -> Fleet:
    """Return the fleet before anyone changes it: BALKAN-2-SIM and BALKAN-1-SIM."""
    return [
        FleetSpacecraft(
            norad_id=BALKAN_2,
            name="BALKAN-2-SIM",
            colour="white",
            model="6U",
            slot=0,
            added_at=datetime(2026, 5, 3, tzinfo=UTC),
        ),
        FleetSpacecraft(
            norad_id=BALKAN_1,
            name="BALKAN-1-SIM",
            colour="pink",
            model="16U",
            slot=1,
            added_at=now,
        ),
    ]


def flying(fleet: Fleet) -> Fleet:
    """Return the spacecraft that haven't been retired, in slot order."""
    return sorted((each for each in fleet if each.retired_at is None), key=lambda each: each.slot)


class FleetFile:
    """The fleet's file in the `orbit-data` folder."""

    def __init__(self, folder: Path) -> None:
        """Read and write the file in `folder`."""
        self._file = folder / FLEET_FILE_NAME

    def read(self) -> Fleet | None:
        """Return the fleet, or None when there is no file yet or it can't be read."""
        try:
            return _FLEET.validate_json(self._file.read_bytes())
        except FileNotFoundError:
            return None
        except (OSError, ValidationError) as error:
            logger.warning("The fleet at %s can't be read (%s)", self._file, error)
            return None

    def load_or_start(self, now: datetime) -> Fleet:
        """Return the fleet, writing the first one when there is no file.

        A file that isn't a fleet is kept aside, never overwritten, and BALKAN-2-SIM and
        BALKAN-1-SIM fly on. One the disk won't give raises OSError and is left alone: the fleet
        in it may be good, and starting over would hand its slots out again.
        """
        try:
            return _FLEET.validate_json(self._file.read_bytes())
        except FileNotFoundError:
            pass
        except ValidationError as error:
            logger.warning("%s isn't a fleet (%s); it is kept aside", self._file, error)
            self._file.replace(self._file.with_suffix(f".unreadable-{now:%Y%m%dT%H%M%S}"))
        fleet = first_fleet(now)
        self.write(fleet)
        return fleet

    def write(self, fleet: Fleet) -> None:
        """Replace the file in one step, so a crash never leaves half of it."""
        partial = self._file.with_suffix(".partial")
        partial.write_text(json.dumps(_FLEET.dump_python(fleet, mode="json"), indent=2))
        partial.replace(self._file)
