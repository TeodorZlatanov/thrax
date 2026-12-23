"""The HTTP endpoints of the Imaging Plans: building the Draft and recording its uplink."""

from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, StringConstraints

from thrax.ops.images import payload_store
from thrax.ops.imaging_plans import (
    DraftPlan,
    ImagingPlans,
    ImagingPlanStore,
    plan_commands,
    plan_problems,
    store_bytes,
)
from thrax.ops.logbook import LIVE
from thrax.ops.missions import Mission, Missions


class NewCapture(BaseModel):
    """An Imaging Opportunity to capture, by its id, and the bands to take."""

    opportunity_id: str
    bands: Literal["PAN", "ALL"]


class DraftEnding(BaseModel):
    """The ADCS mode the Draft plan leaves BALKAN-2-SIM in."""

    ending_adcs_mode: Literal["NADIR", "SUN"]


class UplinkedCommands(BaseModel):
    """The ids Yamcs gave the Draft's Commands, in the order the Draft listed them."""

    command_ids: list[Annotated[str, StringConstraints(min_length=1)]]


def add_imaging_plan_routes(app: FastAPI, *, pool: ConnectionPool, missions: Missions) -> None:
    """Add the endpoints of the Imaging Plans of `missions`, kept through `pool`, to `app`."""

    def imaging_plans(mission: str) -> ImagingPlans:
        """The mission's Draft, with its Commands and problems as of now, and its uplinked plans."""
        records = missions.of(mission)
        now = records.now()
        draft, uplinked = ImagingPlanStore(pool, mission, records.model).plans(now)
        store = payload_store(records.yamcs, None)
        entries = records.yamcs.received_value("SCHEDULE_COUNT")
        opportunities = (
            None
            if records.flight_dynamics is None
            else records.flight_dynamics.imaging_opportunities()
        )
        free = (
            None
            if store.used_mb is None
            else store_bytes(records.model) - store.used_mb * 1_000_000
        )
        return ImagingPlans(
            draft=DraftPlan(
                **draft.model_dump(),
                total_bytes=sum(capture.size_bytes for capture in draft.captures),
                free_bytes=free,
                commands=plan_commands(list(draft.captures), draft.ending_adcs_mode),
                problems=plan_problems(
                    list(draft.captures),
                    now=now,
                    opportunities=opportunities,
                    free_bytes=free,
                    schedule_entries=(
                        None
                        if entries is None or isinstance(entries.value, str)
                        else int(entries.value)
                    ),
                    model=records.model,
                ),
            ),
            uplinked=uplinked,
        )

    @app.get("/imaging-plans")
    def list_imaging_plans(mission: Mission = LIVE) -> ImagingPlans:
        """Return the mission's Draft, with its Commands and problems, and its uplinked plans."""
        return imaging_plans(mission)

    @app.post(
        "/imaging-plans/draft/captures",
        status_code=201,
        responses={
            404: {"description": "No such opportunity"},
            409: {"description": "The spacecraft carries no imager"},
            503: {"description": "No FD"},
        },
    )
    def add_capture(request: NewCapture, mission: Mission = LIVE) -> ImagingPlans:
        """Add a capture of an Imaging Opportunity at its best moment to the Draft."""
        records = missions.of(mission, writing=True)
        if not records.has_imager:
            raise HTTPException(409, "This spacecraft carries no imager.")
        source = records.flight_dynamics
        opportunities = None if source is None else source.imaging_opportunities()
        areas = None if source is None else source.areas_of_interest()
        if opportunities is None or areas is None:
            raise HTTPException(503, "Flight Dynamics isn't responding.")
        opportunity = next(
            (each for each in opportunities if each.id == request.opportunity_id), None
        )
        area = (
            None
            if opportunity is None
            else next((each for each in areas if each.id == opportunity.area_id), None)
        )
        if opportunity is None or area is None:
            raise HTTPException(404, "That Imaging Opportunity has ended or moved.")
        ImagingPlanStore(pool, mission).add_capture(records.now(), area, opportunity, request.bands)
        return imaging_plans(mission)

    @app.delete(
        "/imaging-plans/draft/captures/{capture_id}",
        responses={404: {"description": "Not in the Draft"}},
    )
    def remove_capture(capture_id: int, mission: Mission = LIVE) -> ImagingPlans:
        """Take a capture out of the Draft."""
        records = missions.of(mission, writing=True)
        if not ImagingPlanStore(pool, mission).remove_capture(records.now(), capture_id):
            raise HTTPException(404, "The Draft has no such capture.")
        return imaging_plans(mission)

    @app.put("/imaging-plans/draft")
    def set_draft_ending(request: DraftEnding, mission: Mission = LIVE) -> ImagingPlans:
        """Set the ADCS mode the Draft ends in."""
        records = missions.of(mission, writing=True)
        ImagingPlanStore(pool, mission).set_ending(records.now(), request.ending_adcs_mode)
        return imaging_plans(mission)

    @app.post(
        "/imaging-plans/draft/uplinked",
        responses={409: {"description": "The ids don't match the Draft's Commands"}},
    )
    def record_uplink(request: UplinkedCommands, mission: Mission = LIVE) -> ImagingPlans:
        """Record the Draft's Commands as sent, by their Yamcs ids; a new empty Draft follows."""
        records = missions.of(mission, writing=True)
        commands = imaging_plans(mission).draft.commands
        if not commands or len(commands) != len(request.command_ids):
            raise HTTPException(409, f"The Draft has {len(commands)} Commands to record.")
        ImagingPlanStore(pool, mission).uplink(records.now(), commands, request.command_ids)
        return imaging_plans(mission)
