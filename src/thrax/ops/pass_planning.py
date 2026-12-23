"""Reads what the Pass plan is worked out from, and answers it to S19."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from thrax.fleet.registry import MOST_FLYING, FleetSpacecraft, flying
from thrax.ground_stations.catalogue import GroundStation
from thrax.made_by import Who
from thrax.ops.choice_entries import ChoicesSource, PlannedChoice, PredictedConflict
from thrax.ops.fleet_client import KnownFleet
from thrax.ops.flight_dynamics_client import FlightDynamicsSource, PredictedPass
from thrax.ops.images import LOOK_BACK as DOWNLINKS_LOOK_BACK
from thrax.ops.images import Image, file_downlinks
from thrax.ops.pass_plan import (
    Need,
    PassPlan,
    PassPlanComputing,
    PlannedPass,
    StationAbility,
    WantedStation,
    propose,
)
from thrax.ops.pass_plans import ApprovedSpan, PassPlans, PlanChange
from thrax.ops.stations_client import StationsSource
from thrax.ops.watchdog import QUEUED_AT_MOST, WATCHDOGS, watchdog_runs_out_at
from thrax.ops.yamcs_client import YamcsSource


@dataclass(frozen=True)
class PlannedFrom:
    """What one spacecraft's part of the plan is read from."""

    stations: StationsSource
    flight_dynamics: FlightDynamicsSource
    yamcs: YamcsSource
    images: Callable[[], list[Image]]


class ApprovedPlan(ApprovedSpan):
    """The approved plan the stations follow."""

    uncovered: int
    """The conflicts it says nothing of: they appeared since, or lie after its end."""


class ProposedPlan(PassPlan):
    """The proposal, beside the approved plan if there is one."""

    approved: ApprovedPlan | None


class ProposalChange(BaseModel):
    """Who the Operator gives a conflict of the proposal to; None gives it back to its points."""

    conflict_id: str
    spacecraft: int | None


class SeenDecision(BaseModel):
    """A conflict as the Operator saw it decided when they approved."""

    conflict_id: str
    overlap_start: AwareDatetime
    spacecraft: int


class Approval(BaseModel):
    """What the Operator approves: every decision on their screen that could still change."""

    decisions: Annotated[list[SeenDecision], Field(max_length=1000)]


class ApprovalResult(BaseModel):
    """How many conflicts the stations now follow the plan in, and how many had begun."""

    approved: int
    begun: int


CHANGED = "The plan changed while you were looking. Check it and approve again."


def _last_contact(stations: StationsSource, added_at: datetime, now: datetime) -> datetime | None:
    """Return when a station last heard the spacecraft; None when it can't be read.

    One never heard counts from when it was added.
    """
    links, logged = stations.in_contact(), stations.finished_passes()
    if links is None or logged is None:
        return None
    if any(link.frames_received > 0 for link in links):
        return now
    return max([added_at, *(each.los for each in logged if each.frames_received > 0)])


def _need(spacecraft: FleetSpacecraft, source: PlannedFrom, now: datetime) -> Need:
    held = source.yamcs.held_command_ids()
    watchdog = WATCHDOGS[spacecraft.model]
    commands = source.yamcs.commands_since(now - watchdog - QUEUED_AT_MOST)
    transfers = source.yamcs.file_transfers(now - DOWNLINKS_LOOK_BACK)
    taken = source.yamcs.commands_since(now - DOWNLINKS_LOOK_BACK)
    return Need(
        priority=spacecraft.priority,
        commands_wait=None if held is None else bool(held),
        downlinks_wait=None
        if transfers is None or taken is None
        else any(
            each.state != "completed" for each in file_downlinks(transfers, taken, source.images())
        ),
        last_contact=_last_contact(source.stations, spacecraft.added_at, now),
        watchdog_runs_out_at=None
        if commands is None
        else watchdog_runs_out_at(
            commands, added_at=spacecraft.added_at, watchdog=watchdog, now=now
        ),
    )


def _planned(spacecraft: int, found: PredictedPass) -> PlannedPass:
    return PlannedPass(
        spacecraft=spacecraft,
        pass_id=found.id,
        station_id=found.station_id,
        aos=found.aos,
        los=found.los,
        max_elevation_deg=found.max_elevation_deg,
    )


def _change_about(conflict: PredictedConflict, changes: list[PlanChange]) -> PlanChange | None:
    """Return the newest of `changes`, newest first, about `conflict`."""
    one, other = (each.spacecraft for each in conflict.passes)
    return next(
        (
            each
            for each in changes
            if each.is_about(conflict.station_id, one, other, conflict.overlap_start)
        ),
        None,
    )


def _by_hand(conflict: PredictedConflict, changes: list[PlanChange]) -> int | None:
    """Return who the Operator gave `conflict` to, on S4 or S19, whichever came last."""
    change = _change_about(conflict, changes)
    chosen_at = conflict.chosen_by_hand_at
    if change is not None and (chosen_at is None or change.made_at > chosen_at):
        return change.chosen
    return None if chosen_at is None else conflict.gets_the_station


def _wanted(conflict: PredictedConflict, changes: list[PlanChange], now: datetime) -> WantedStation:
    first, second = (
        PlannedPass(
            spacecraft=each.spacecraft,
            pass_id=each.pass_id,
            station_id=conflict.station_id,
            aos=each.aos,
            los=each.los,
            max_elevation_deg=each.max_elevation_deg,
        )
        for each in conflict.passes
    )
    begun = conflict.settled or conflict.overlap_start <= now
    return WantedStation(
        id=conflict.id,
        first=first,
        second=second,
        chosen=conflict.gets_the_station if begun else _by_hand(conflict, changes),
        begun=begun,
        stands=conflict.gets_the_station,
    )


def add_pass_plan_routes(
    app: FastAPI,
    *,
    fleet: KnownFleet,
    source_of: Callable[[FleetSpacecraft], PlannedFrom],
    conflicts: ChoicesSource,
    stations: list[GroundStation],
    plans: PassPlans,
    now: Callable[[], datetime],
) -> None:
    """Add S19's Pass plan to `app`, for the Live Mission's `fleet`.

    Approving one has the stations follow it through `conflicts`, and keeps it in `plans`.
    """
    abilities = {
        each.id: StationAbility(can_transmit=each.can_transmit, has_sband=each.has_sband)
        for each in stations
    }

    def predicted() -> list[PredictedConflict]:
        found = conflicts.conflicts()
        if found is None:
            raise HTTPException(503, "The Station conflicts can't be read.")
        return found

    def proposal(at: datetime) -> tuple[PassPlan, list[PredictedConflict]] | PassPlanComputing:
        """Work the plan out as of `at`, with the conflicts it is about."""
        flown = flying(fleet.refresh())

        def read(spacecraft: FleetSpacecraft) -> tuple[Need, list[PredictedPass] | None]:
            source = source_of(spacecraft)
            return _need(spacecraft, source, at), source.flight_dynamics.passes()

        with ThreadPoolExecutor(MOST_FLYING, thread_name_prefix="pass-plan") as threads:
            read_of = dict(
                zip((each.norad_id for each in flown), threads.map(read, flown), strict=True)
            )
        missing = [spacecraft for spacecraft, (_, listed) in read_of.items() if listed is None]
        if missing:
            return PassPlanComputing(waiting_for=missing)
        # Read after the Passes: Flight Dynamics finds conflicts only among those it has predicted,
        # so read first, they could lack a spacecraft whose Passes came a moment later.
        found = predicted()
        changes = plans.changes(at)
        wanted = [
            each
            for each in (_wanted(conflict, changes, at) for conflict in found)
            if each.first.spacecraft in read_of and each.second.spacecraft in read_of
        ]
        # The conflicts' own Passes stand over the listed ones: a new element set may have moved
        # one of the two answers by seconds.
        passes = {
            (spacecraft, each.id): _planned(spacecraft, each)
            for spacecraft, (_, listed) in read_of.items()
            for each in listed or []
            if each.maintenance is None
        } | {
            (each.spacecraft, each.pass_id): each
            for pair in wanted
            for each in (pair.first, pair.second)
        }
        plan = propose(
            now=at,
            passes=list(passes.values()),
            wanted=wanted,
            needs={spacecraft: need for spacecraft, (need, _) in read_of.items()},
            stations=abilities,
        )
        return plan, found

    @app.get("/pass-plan", responses={503: {"description": "The conflicts can't be read"}})
    def read_pass_plan() -> ProposedPlan | PassPlanComputing:
        """Propose who gets each station over the next 24 hours; it changes nothing."""
        at = now()
        proposed = proposal(at)
        if isinstance(proposed, PassPlanComputing):
            return proposed
        plan, found = proposed
        span = plans.newest(at)
        uncovered = sum(each.chosen_at is None and each.overlap_start > at for each in found)
        return ProposedPlan(
            **dict(plan),
            approved=None if span is None else ApprovedPlan(**dict(span), uncovered=uncovered),
        )

    @app.put(
        "/pass-plan/change",
        status_code=204,
        responses={
            404: {"description": "No such conflict: it is over, or a new prediction moved it"},
            409: {"description": "The overlap has begun"},
            422: {"description": "That spacecraft isn't part of it"},
        },
    )
    def change_proposal(change: ProposalChange, by: Who) -> None:
        """Give a conflict of the proposal to one of the two, or back to its points."""
        at = now()
        conflict = next((each for each in predicted() if each.id == change.conflict_id), None)
        if conflict is None:
            raise HTTPException(404, "That Station conflict is over, or its times have moved.")
        first, second = (each.spacecraft for each in conflict.passes)
        if change.spacecraft not in (first, second, None):
            raise HTTPException(422, f"{change.spacecraft} isn't part of this Station conflict")
        if conflict.settled or conflict.overlap_start <= at:
            raise HTTPException(409, "The overlap has begun, so it stays as it is.")
        plans.change(
            PlanChange(
                station_id=conflict.station_id,
                first_spacecraft=first,
                second_spacecraft=second,
                overlap_start=conflict.overlap_start,
                overlap_end=conflict.overlap_end,
                chosen=change.spacecraft,
                made_at=at,
            ),
            by=by,
        )

    @app.post(
        "/pass-plan/approve",
        responses={
            409: {"description": "The plan isn't the one the Operator saw"},
            503: {"description": "The plan can't be worked out, or the stations can't be told"},
        },
    )
    def approve(approval: Approval, by: Who) -> ApprovalResult:
        """Have the stations follow the plan the Operator saw.

        An overlap that has begun since stays as it is. Any other difference refuses the approval.
        """
        at = now()
        proposed = proposal(at)
        if isinstance(proposed, PassPlanComputing):
            raise HTTPException(503, "Some Passes aren't predicted yet. Try again in a minute.")
        plan, found = proposed
        still_open = {each.id: each for each in plan.conflicts if each.decided_by != "begun"}
        seen = [each for each in approval.decisions if each.overlap_start > at]
        for each in seen:
            decision = still_open.get(each.conflict_id)
            if decision is None or decision.gets_the_station != each.spacecraft:
                raise HTTPException(409, CHANGED)
        # A choice made on S4 already stands, and stays the Operator's own.
        on_s4 = {
            each.id: each.gets_the_station for each in found if each.chosen_by_hand_at is not None
        }
        taken = conflicts.take_plan(
            [
                PlannedChoice(conflict_id=each.conflict_id, spacecraft=each.spacecraft)
                for each in seen
                if on_s4.get(each.conflict_id) != each.spacecraft
            ]
        )
        if taken is None:
            raise HTTPException(503, "Couldn't reach the Ground Station Emulator. Try again.")
        plans.approve(plan, [still_open[each.conflict_id] for each in seen], at, by=by)
        return ApprovalResult(
            approved=len(seen) - taken.left,
            begun=len(approval.decisions) - len(seen) + taken.left,
        )
