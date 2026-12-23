"""The HTTP endpoints of the Anomalies: opening, editing, moving on, and their views and links."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Annotated

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, StringConstraints

from thrax.made_by import Who
from thrax.ops.anomalies import (
    Anomaly,
    AnomalyNotFound,
    AnomalyState,
    AnomalySummary,
    ChangeRefused,
    NeedsResolution,
    NewLink,
    NewView,
)
from thrax.ops.logbook import LIVE
from thrax.ops.mdb import MdbNames
from thrax.ops.missions import Mission, MissionOrFleet, Missions
from thrax.ops.request_fields import Text


class NewAnomaly(BaseModel):
    """An Anomaly to open, with the first links and views it comes with from S9 or S11."""

    title: Text
    description: str = ""
    links: list[NewLink] = []
    views: list[NewView] = []


class AnomalyEdit(BaseModel):
    """A new title or description; a field left out stays as it is."""

    title: Text | None = None
    description: str | None = None


class StateRequest(BaseModel):
    """The state to move an Anomaly to; CLOSED needs a resolution."""

    state: AnomalyState
    resolution: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None


def add_anomaly_routes(app: FastAPI, *, missions: Missions, names: MdbNames) -> None:
    """Add the endpoints of the Anomalies of `missions` to `app`.

    A view's parameter must be one of `names`.
    """

    def checked_view(view: NewView) -> NewView:
        """Refuse a view of an unknown parameter, or one that ends before it starts, with 422."""
        if view.parameter not in names.parameters:
            raise HTTPException(422, f"{view.parameter} isn't a Telemetry parameter")
        if view.end <= view.start:
            raise HTTPException(422, "End must be after the start")
        return view

    @app.get("/anomalies")
    def list_anomalies(mission: MissionOrFleet = LIVE) -> list[AnomalySummary]:
        """Return every Anomaly: OPEN and INVESTIGATING first, then CLOSED."""
        return missions.anomalies_of(mission).all()

    @app.post("/anomalies", status_code=201, responses={422: {"description": "A bad view"}})
    def open_anomaly(request: NewAnomaly, by: Who, mission: Mission = LIVE) -> Anomaly:
        """Open an Anomaly, OPEN, with any first links and views; the Logbook records it."""
        views = [checked_view(view) for view in request.views]
        return missions.of(mission, writing=True).anomalies.open(
            request.title,
            request.description.strip(),
            missions.of(mission, writing=True).now(),
            request.links,
            views,
            by=by,
        )

    @app.get("/anomalies/{number}", responses={404: {"description": "No such Anomaly"}})
    def read_anomaly(number: int, mission: Mission = LIVE) -> Anomaly:
        """Return one Anomaly with its views, links and history."""
        with _anomaly_refusals():
            return missions.of(mission).anomalies.get(number)

    @app.patch(
        "/anomalies/{number}",
        responses={404: {"description": "No such Anomaly"}, 409: {"description": "CLOSED"}},
    )
    def edit_anomaly(number: int, request: AnomalyEdit, mission: Mission = LIVE) -> Anomaly:
        """Change the title or description, unless the Anomaly is CLOSED."""
        description = None if request.description is None else request.description.strip()
        with _anomaly_refusals():
            return missions.of(mission, writing=True).anomalies.edit(
                number, request.title, description, missions.of(mission, writing=True).now()
            )

    @app.post(
        "/anomalies/{number}/state",
        responses={
            404: {"description": "No such Anomaly"},
            409: {"description": "A change the rules refuse"},
            422: {"description": "CLOSED without a resolution"},
        },
    )
    def change_anomaly_state(
        number: int, request: StateRequest, by: Who, mission: Mission = LIVE
    ) -> Anomaly:
        """Start investigating, close with a resolution, or reopen; the Logbook records it."""
        with _anomaly_refusals():
            return missions.of(mission, writing=True).anomalies.change_state(
                number,
                request.state,
                request.resolution,
                missions.of(mission, writing=True).now(),
                by=by,
            )

    @app.post(
        "/anomalies/{number}/views",
        responses={404: {"description": "No such Anomaly"}, 422: {"description": "A bad view"}},
    )
    def add_anomaly_view(
        number: int, request: NewView, by: Who, mission: Mission = LIVE
    ) -> Anomaly:
        """Save a Telemetry view: a parameter over a time range."""
        view = checked_view(request)
        with _anomaly_refusals():
            return missions.of(mission, writing=True).anomalies.add_view(
                number, view, missions.of(mission, writing=True).now(), by=by
            )

    @app.post("/anomalies/{number}/links", responses={404: {"description": "No such Anomaly"}})
    def add_anomaly_link(
        number: int, request: NewLink, by: Who, mission: Mission = LIVE
    ) -> Anomaly:
        """Link an alarm, a Logbook entry or a run; the same link again changes nothing."""
        with _anomaly_refusals():
            return missions.of(mission, writing=True).anomalies.add_link(
                number, request, missions.of(mission, writing=True).now(), by=by
            )


@contextmanager
def _anomaly_refusals() -> Generator[None]:
    """Answer a missing Anomaly with 404, a refused change with 409, and no resolution with 422."""
    try:
        yield
    except AnomalyNotFound as error:
        raise HTTPException(404, str(error)) from error
    except ChangeRefused as error:
        raise HTTPException(409, str(error)) from error
    except NeedsResolution as error:
        raise HTTPException(422, str(error)) from error
