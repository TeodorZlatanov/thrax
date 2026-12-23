"""The HTTP endpoints of the Operator's Commands: queueing, releasing and removing one.

The browser can only read Yamcs, so what the Operator does there goes through here (ADR 0007).
"""

from typing import Annotated

from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from thrax.made_by import Who
from thrax.ops.logbook import LIVE
from thrax.ops.mdb import MdbNames
from thrax.ops.missions import Mission, MissionOrFleet, Missions
from thrax.ops.yamcs_changes import YamcsChange
from thrax.ops.yamcs_client import CommandArguments
from thrax.ops.yamcs_refusals import yamcs_refusals


class NewCommand(BaseModel):
    """A Command to queue, by its name and arguments in the spacecraft database."""

    name: Annotated[str, Field(max_length=100)]
    arguments: CommandArguments = {}
    run_at: AwareDatetime | None = None
    """When the Onboard Schedule runs it; None runs it as it arrives."""


class QueuedCommand(BaseModel):
    """The Command just queued, by the id Yamcs gave it."""

    id: str


def add_command_routes(app: FastAPI, *, missions: Missions, names: MdbNames) -> None:
    """Add the endpoints that change the Command queues of `missions`.

    Only a Command of `names`, the spacecraft database, is taken.
    """

    @app.post(
        "/commands",
        status_code=201,
        responses={
            409: {"description": "Yamcs refused it, with its reason"},
            422: {"description": "No such Command"},
            503: {"description": "Yamcs isn't responding"},
        },
    )
    def queue_command(command: NewCommand, by: Who, mission: Mission = LIVE) -> QueuedCommand:
        """Put a Command in the next-pass queue, where it waits to be released."""
        if command.name not in names.commands:
            raise HTTPException(422, f"{command.name} isn't a Command")
        yamcs = missions.of(mission, writing=True).yamcs
        with yamcs_refusals():
            return QueuedCommand(
                id=yamcs.issue(command.name, command.arguments, command.run_at, by=by)
            )

    @app.post(
        "/commands/{command_id}/release",
        status_code=204,
        responses={
            409: {"description": "It isn't in the queue any more"},
            503: {"description": "Yamcs isn't responding"},
        },
    )
    def release_command(command_id: str, by: Who, mission: Mission = LIVE) -> None:
        """Send a Command held in the next-pass queue."""
        records = missions.of(mission, writing=True)
        with (
            yamcs_refusals(),
            records.yamcs_changes.of_command(command_id, "release", at=records.now(), by=by),
        ):
            records.yamcs.release_held(command_id)

    @app.delete(
        "/commands/{command_id}",
        status_code=204,
        responses={
            409: {"description": "It isn't in the queue any more"},
            503: {"description": "Yamcs isn't responding"},
        },
    )
    def remove_command(command_id: str, by: Who, mission: Mission = LIVE) -> None:
        """Take a Command out of the next-pass queue; it never goes up."""
        records = missions.of(mission, writing=True)
        with (
            yamcs_refusals(),
            records.yamcs_changes.of_command(command_id, "remove", at=records.now(), by=by),
        ):
            records.yamcs.remove_held(command_id)

    @app.get("/yamcs-changes")
    def read_yamcs_changes(mission: MissionOrFleet = LIVE) -> list[YamcsChange]:
        """Return who released, removed, acknowledged or shelved what in Yamcs, newest first."""
        return missions.yamcs_changes_of(mission).newest()
