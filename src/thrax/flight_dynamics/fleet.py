"""The fleet's endpoints: which spacecraft fly, adding and retiring one, and Station conflicts."""

import threading
from collections import deque
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException
from fastapi import Path as PathParameter
from pydantic import BaseModel, Field

from thrax.astro.frames import WGS84_EQUATORIAL_RADIUS_KM
from thrax.astro.orbital_period import semi_major_axis_from_mean_motion
from thrax.element_sets.store import ElementSetStore, StoredElementSet
from thrax.fleet.registry import (
    BALKAN_2,
    MOST_EVER,
    MOST_FLYING,
    Colour,
    Fleet,
    FleetFile,
    FleetSpacecraft,
    Priority,
    SpacecraftName,
    flying,
)
from thrax.flight_dynamics.celestrak import NO_ORBIT, CelesTrak, CelesTrakSource
from thrax.flight_dynamics.orbit_data import (
    ALARM_AGE,
    FETCH_WINDOW,
    OrbitData,
    is_fetch_due,
    next_fetch_at,
)
from thrax.flight_dynamics.predictions import Predictions
from thrax.flight_dynamics.station_conflicts import (
    SpacecraftPass,
    next_pass_after,
    station_conflicts,
)
from thrax.made_by import MadeBy, Who
from thrax.spacecraft_model.figures import ModelName

CONFLICTS_AHEAD = timedelta(hours=24)

HIGHEST_KM = 2000
"""The top of low orbit. Higher up a Pass lasts hours, which the stations aren't shared for."""

LOOKUPS_PER_WINDOW = 20
"""New numbers asked of CelesTrak in two hours at most: it blocks an address after 50 errors."""

type NoradId = Annotated[int, PathParameter(ge=1, le=999_999_999)]


class FlyingSpacecraft(BaseModel):
    """One spacecraft of the fleet as every screen knows it."""

    norad_id: int
    name: str
    colour: Colour
    model: ModelName
    has_imager: bool
    yamcs_instance: str
    mission: str
    slot: int
    added_at: datetime
    retired_at: datetime | None
    can_retire: bool
    automatic_passes: bool
    automatic_passes_turned_at: datetime | None
    automatic_passes_turned_by: MadeBy | None
    priority: Priority
    priority_set_at: datetime | None
    priority_set_by: MadeBy | None


class AutomaticPasses(BaseModel):
    """The Automatic Passes switch, as S17 turns it."""

    on: bool


class NewPriority(BaseModel):
    """A spacecraft's priority, as S19 sets it."""

    priority: Priority


class FoundOrbit(BaseModel):
    """A satellite's orbit from CelesTrak, shown before anything is added."""

    norad_id: int
    object_name: str
    epoch: datetime
    age_hours: float
    mean_altitude_km: float
    inclination_deg: float
    problem: str | None
    """Why it can't be added, if it can't."""


class NewSpacecraft(BaseModel):
    """A spacecraft to add: the satellite it shadows, and what it is called and looks like."""

    norad_id: Annotated[int, Field(ge=1, le=999_999_999)]
    name: SpacecraftName
    colour: Colour
    model: ModelName
    has_imager: bool = True


class ConflictingPass(BaseModel):
    """One of the two Passes that want the station at once."""

    spacecraft: int
    pass_id: str
    aos: datetime
    los: datetime
    max_elevation_deg: float
    next_aos: datetime | None
    """The spacecraft's next usable Pass over any station, None if none is predicted."""


class PredictedConflict(BaseModel):
    """Two spacecraft in one station's view at once, the earlier AOS first."""

    id: str
    station_id: str
    overlap_start: datetime
    overlap_end: datetime
    passes: tuple[ConflictingPass, ConflictingPass]


def _shown(spacecraft: FleetSpacecraft) -> FlyingSpacecraft:
    return FlyingSpacecraft(
        norad_id=spacecraft.norad_id,
        name=spacecraft.name,
        colour=spacecraft.colour,
        model=spacecraft.model,
        has_imager=spacecraft.has_imager,
        yamcs_instance=spacecraft.yamcs_instance,
        mission=spacecraft.mission,
        slot=spacecraft.slot,
        added_at=spacecraft.added_at,
        retired_at=spacecraft.retired_at,
        can_retire=spacecraft.norad_id != BALKAN_2 and spacecraft.retired_at is None,
        automatic_passes=spacecraft.automatic_passes,
        automatic_passes_turned_at=spacecraft.automatic_passes_turned_at,
        automatic_passes_turned_by=spacecraft.automatic_passes_turned_by,
        priority=spacecraft.priority,
        priority_set_at=spacecraft.priority_set_at,
        priority_set_by=spacecraft.priority_set_by,
    )


def refusal(fleet: Fleet, norad_id: int) -> str | None:
    """Return why `norad_id` can't be added to `fleet`, whatever its orbit; None when it can."""
    known = next((each for each in fleet if each.norad_id == norad_id), None)
    if known is not None and known.retired_at is None:
        return f"{known.name} already flies {norad_id}."
    if known is not None:
        return f"{known.name} flew {norad_id} and was retired. Its records are kept under it."
    if len(flying(fleet)) >= MOST_FLYING:
        return f"{MOST_FLYING} spacecraft are flying. Retire one first."
    if len(fleet) >= MOST_EVER:
        return f"Thrax keeps the records of {MOST_EVER} spacecraft at most."
    return None


def add_fleet_routes(
    app: FastAPI,
    *,
    fleet: FleetFile,
    folder: Path,
    predicted: Mapping[int, Predictions],
    celestrak: Callable[[int], CelesTrakSource] = CelesTrak,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    """Add the fleet's endpoints to `app`: `fleet` is its file, `folder` holds the element sets.

    `predicted` holds each spacecraft's predictions, by catalogue number.
    """
    changing = threading.Lock()
    looking_up = threading.Lock()
    looked_up: deque[datetime] = deque(maxlen=LOOKUPS_PER_WINDOW)

    def current() -> Fleet:
        read = fleet.read()
        if read is None:
            raise HTTPException(503, "The fleet can't be read.")
        return read

    def newest_orbit(norad_id: int) -> StoredElementSet:
        """Return the satellite's element set, asking CelesTrak at most once per update."""
        with looking_up:
            at = now()
            orbit = OrbitData(
                celestrak=celestrak(norad_id), store=ElementSetStore(folder, norad_id)
            )
            if is_fetch_due(orbit.last_attempt(), at):
                if len(looked_up) == LOOKUPS_PER_WINDOW and at < looked_up[0] + FETCH_WINDOW:
                    raise HTTPException(
                        503,
                        "Too many numbers were looked up. "
                        f"Try again at {looked_up[0] + FETCH_WINDOW:%H:%M} UTC.",
                    )
                looked_up.append(at)
                orbit.refresh_if_due(at)
        if orbit.current is not None:
            return orbit.current.element_set
        attempt = orbit.last_attempt()
        if attempt is not None and attempt.message.startswith(NO_ORBIT):
            raise HTTPException(404, attempt.message)
        again = next_fetch_at(attempt, now())
        raise HTTPException(503, f"Couldn't reach CelesTrak. Try again at {again:%H:%M} UTC.")

    def found(norad_id: int) -> FoundOrbit:
        fleet_now = current()
        why_not = refusal(fleet_now, norad_id)
        if any(each.norad_id == norad_id for each in fleet_now):
            # Its own Flight Dynamics asks CelesTrak for it, or it is retired for good.
            raise HTTPException(409, why_not)
        stored = newest_orbit(norad_id)
        omm = stored.element_set
        age = now() - stored.epoch
        semi_major_axis_km = semi_major_axis_from_mean_motion(
            mean_motion_rev_per_day=float(omm["MEAN_MOTION"])
        )
        highest_km = (
            semi_major_axis_km * (1 + float(omm["ECCENTRICITY"])) - WGS84_EQUATORIAL_RADIUS_KM
        )
        if why_not is None and highest_km > HIGHEST_KM:
            why_not = (
                f"It climbs to {highest_km:,.0f} km. "
                f"Thrax flies low orbits, up to {HIGHEST_KM:,} km."
            )
        if why_not is None and age > ALARM_AGE:
            why_not = f"Its element set is {age.days} days old, so its Passes can't be trusted."
        return FoundOrbit(
            norad_id=norad_id,
            object_name=str(omm.get("OBJECT_NAME", norad_id)),
            epoch=stored.epoch,
            age_hours=age / timedelta(hours=1),
            mean_altitude_km=semi_major_axis_km - WGS84_EQUATORIAL_RADIUS_KM,
            inclination_deg=float(omm["INCLINATION"]),
            problem=why_not,
        )

    @app.get("/fleet")
    def read_fleet() -> list[FlyingSpacecraft]:
        """Return every spacecraft, flying and retired, in the order they were added."""
        return [_shown(each) for each in sorted(current(), key=lambda each: each.slot)]

    @app.get(
        "/fleet/lookup/{norad_id}",
        responses={
            404: {"description": "CelesTrak has no such number"},
            409: {"description": "Flying already, or retired"},
            503: {"description": "CelesTrak can't be asked now"},
        },
    )
    def look_up(norad_id: NoradId) -> FoundOrbit:
        """Return a satellite's orbit from CelesTrak, and why it can't be added, if it can't."""
        return found(norad_id)

    @app.post(
        "/fleet",
        status_code=201,
        responses={409: {"description": "It can't be added; the detail says why"}},
    )
    def add_spacecraft(request: NewSpacecraft, by: Who) -> FlyingSpacecraft:
        """Add a spacecraft; every service picks it up within seconds."""
        with changing:
            problem = found(request.norad_id).problem
            if problem is not None:
                raise HTTPException(409, problem)
            flown = current()
            if any(each.name == request.name for each in flown):
                raise HTTPException(409, f"There is a {request.name} already.")
            if any(each.colour == request.colour for each in flying(flown)):
                raise HTTPException(409, "Another spacecraft has that colour.")
            added = FleetSpacecraft(
                norad_id=request.norad_id,
                name=request.name,
                colour=request.colour,
                model=request.model,
                has_imager=request.has_imager,
                slot=max(each.slot for each in flown) + 1,
                added_at=now(),
                added_by=by,
            )
            fleet.write([*flown, added])
            return _shown(added)

    @app.post(
        "/fleet/{norad_id}/retire",
        responses={
            404: {"description": "Not in the fleet"},
            409: {"description": "BALKAN-2-SIM, or retired already"},
        },
    )
    def retire(norad_id: NoradId, by: Who) -> FlyingSpacecraft:
        """Stop flying a spacecraft for good; its records are kept."""
        with changing:
            flown = current()
            spacecraft = next((each for each in flown if each.norad_id == norad_id), None)
            if spacecraft is None:
                raise HTTPException(404, f"There is no spacecraft {norad_id}.")
            if norad_id == BALKAN_2:
                raise HTTPException(409, "BALKAN-2-SIM can't be retired: Scenarios fly it.")
            if spacecraft.retired_at is not None:
                raise HTTPException(409, f"{spacecraft.name} is retired already.")
            retired = spacecraft.model_copy(update={"retired_at": now(), "retired_by": by})
            fleet.write([retired if each.norad_id == norad_id else each for each in flown])
            return _shown(retired)

    def change(
        norad_id: int, setting: dict[str, object], *, kept_as: str, by: MadeBy | None
    ) -> FlyingSpacecraft:
        """Write one setting of a flying spacecraft; setting it as it is changes nothing.

        `kept_as` starts the names of the two fields that keep when, `_at`, and who, `_by`, which
        its Logbook entry says.
        """
        with changing:
            flown = current()
            spacecraft = next((each for each in flown if each.norad_id == norad_id), None)
            if spacecraft is None:
                raise HTTPException(404, f"There is no spacecraft {norad_id}.")
            if spacecraft.retired_at is not None:
                raise HTTPException(409, f"{spacecraft.name} is retired.")
            if all(getattr(spacecraft, name) == value for name, value in setting.items()):
                return _shown(spacecraft)
            changed = spacecraft.model_copy(
                update={**setting, f"{kept_as}_at": now(), f"{kept_as}_by": by}
            )
            fleet.write([changed if each.norad_id == norad_id else each for each in flown])
            return _shown(changed)

    @app.put(
        "/fleet/{norad_id}/automatic-passes",
        responses={
            404: {"description": "Not in the fleet"},
            409: {"description": "Retired"},
        },
    )
    def switch_automatic_passes(
        norad_id: NoradId, switch: AutomaticPasses, by: Who
    ) -> FlyingSpacecraft:
        """Turn a flying spacecraft's Automatic Passes on or off."""
        return change(
            norad_id, {"automatic_passes": switch.on}, kept_as="automatic_passes_turned", by=by
        )

    @app.put(
        "/fleet/{norad_id}/priority",
        responses={
            404: {"description": "Not in the fleet"},
            409: {"description": "Retired"},
        },
    )
    def set_priority(norad_id: NoradId, wanted: NewPriority, by: Who) -> FlyingSpacecraft:
        """Set how much a flying spacecraft's Passes weigh in the Pass plan."""
        return change(norad_id, {"priority": wanted.priority}, kept_as="priority_set", by=by)

    @app.get("/station-conflicts")
    def read_station_conflicts() -> list[PredictedConflict]:
        """Return the Station conflicts of the next 24 hours, soonest overlap first."""
        at = now()
        passes = {
            each.norad_id: latest.passes
            for each in flying(current())
            if each.norad_id in predicted
            and (latest := predicted[each.norad_id].latest) is not None
        }

        def side(conflicting: SpacecraftPass) -> ConflictingPass:
            later = next_pass_after(passes[conflicting.norad_id], conflicting)
            return ConflictingPass(
                spacecraft=conflicting.norad_id,
                pass_id=conflicting.station_pass.id,
                aos=conflicting.aos,
                los=conflicting.los,
                max_elevation_deg=conflicting.station_pass.found.max_elevation_deg,
                next_aos=later.found.aos if later else None,
            )

        return [
            PredictedConflict(
                id=conflict.id,
                station_id=conflict.station_id,
                overlap_start=conflict.start,
                overlap_end=conflict.end,
                passes=(side(conflict.first), side(conflict.second)),
            )
            for conflict in station_conflicts(passes, after=at, until=at + CONFLICTS_AHEAD)
        ]
