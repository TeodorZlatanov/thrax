"""Reads what the Pass plan is worked out from, and answers it to S19."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

from fastapi import FastAPI, HTTPException

from thrax.fleet.registry import MOST_FLYING, FleetSpacecraft, flying
from thrax.ground_stations.catalogue import GroundStation
from thrax.ops.choice_entries import ChoicesSource, PredictedConflict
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


def _wanted(conflict: PredictedConflict, now: datetime) -> WantedStation:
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
    by_hand = conflict.chosen_at is not None
    return WantedStation(
        id=conflict.id,
        first=first,
        second=second,
        chosen=conflict.gets_the_station if begun or by_hand else None,
        begun=begun,
    )


def add_pass_plan_routes(
    app: FastAPI,
    *,
    fleet: KnownFleet,
    source_of: Callable[[FleetSpacecraft], PlannedFrom],
    conflicts: ChoicesSource,
    stations: list[GroundStation],
    now: Callable[[], datetime],
) -> None:
    """Add S19's Pass plan to `app`, for the Live Mission's `fleet`."""
    abilities = {
        each.id: StationAbility(can_transmit=each.can_transmit, has_sband=each.has_sband)
        for each in stations
    }

    @app.get("/pass-plan", responses={503: {"description": "The conflicts can't be read"}})
    def read_pass_plan() -> PassPlan | PassPlanComputing:
        """Propose who gets each station over the next 24 hours; it changes nothing."""
        at = now()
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
        found = conflicts.conflicts()
        if found is None:
            raise HTTPException(503, "The Station conflicts can't be read.")
        wanted = [
            each
            for each in (_wanted(conflict, at) for conflict in found)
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
        return propose(
            now=at,
            passes=list(passes.values()),
            wanted=wanted,
            needs={spacecraft: need for spacecraft, (need, _) in read_of.items()},
            stations=abilities,
        )
