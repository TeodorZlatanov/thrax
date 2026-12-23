"""The HTTP endpoints of the handovers: drafting, signing, listing and marking one read."""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from thrax.made_by import Who
from thrax.ops.handovers import (
    DraftOutOfDate,
    Handover,
    HandoverNotFound,
    HandoverReport,
    Handovers,
)
from thrax.ops.request_fields import Text

HANDOVERS_AT_MOST = 100


class NewHandover(BaseModel):
    """A handover to sign: the range it covers, the drafted report, and the summary."""

    covers_from: datetime
    covers_to: datetime
    report: HandoverReport
    summary: Text


class DraftStart(BaseModel):
    """When the next handover's draft starts."""

    covers_from: datetime


def add_handover_routes(app: FastAPI, *, handovers: Handovers, now: Callable[[], datetime]) -> None:
    """Add the endpoints of `handovers` to `app`; `now` times each signing and reading."""

    @app.get("/handovers/draft-start")
    def handover_draft_start() -> DraftStart:
        """When the next draft starts: where the last handover ended, or 24 hours ago."""
        return DraftStart(covers_from=handovers.draft_start(now()))

    @app.post(
        "/handovers",
        status_code=201,
        responses={
            409: {"description": "Another handover was signed since the draft began"},
            422: {"description": "No summary, or a report of the wrong shape"},
        },
    )
    def sign_handover(request: NewHandover, by: Who) -> Handover:
        """Sign a handover; it is kept as signed, and the Logbook records it."""
        if request.covers_to <= request.covers_from:
            raise HTTPException(422, "A handover covers a time after its start")
        try:
            return handovers.sign(
                request.covers_from,
                request.covers_to,
                request.report,
                request.summary,
                now(),
                by=by,
            )
        except DraftOutOfDate as error:
            raise HTTPException(409, str(error)) from error

    @app.get("/handovers")
    def list_handovers(
        limit: Annotated[int, Query(ge=1, le=HANDOVERS_AT_MOST)] = 20,
    ) -> list[Handover]:
        """Return the newest handovers, newest first."""
        return handovers.newest(limit)

    @app.get("/handovers/unread")
    def unread_handover() -> Handover | None:
        """Return the newest handover while it is unread, for S8's card; null otherwise."""
        return handovers.unread()

    @app.get("/handovers/{handover_id}", responses={404: {"description": "No such handover"}})
    def read_handover(handover_id: int) -> Handover:
        """Return one handover, as signed."""
        try:
            return handovers.get(handover_id)
        except HandoverNotFound as error:
            raise HTTPException(404, str(error)) from error

    @app.post("/handovers/{handover_id}/read", responses={404: {"description": "No such handover"}})
    def mark_handover_read(handover_id: int, by: Who) -> Handover:
        """Mark a handover read, so S8 stops showing it; doing it again changes nothing."""
        try:
            return handovers.mark_read(handover_id, now(), by=by)
        except HandoverNotFound as error:
            raise HTTPException(404, str(error)) from error
