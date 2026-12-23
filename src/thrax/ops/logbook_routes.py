"""The HTTP endpoints of the Logbook: reading its entries and adding the Operator's notes."""

from datetime import date, datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from thrax.made_by import Who
from thrax.ops.logbook import LIVE, NEWEST_AT_MOST, EntryKind, LogbookEntry, NotANote
from thrax.ops.missions import Mission, MissionOrFleet, Missions


class NewNote(BaseModel):
    """A note the Operator writes; `corrects` names the note it puts right, if any."""

    text: str = Field(min_length=1)
    corrects: int | None = None


def add_logbook_routes(app: FastAPI, *, missions: Missions) -> None:
    """Add the endpoints of the Logbooks of `missions` to `app`."""

    @app.get("/logbook", responses={422: {"description": "No day, limit or start"}})
    def read_logbook(
        day: date | None = None,
        kind: Annotated[list[EntryKind] | None, Query()] = None,
        limit: Annotated[int | None, Query(ge=1, le=NEWEST_AT_MOST)] = None,
        since: datetime | None = None,
        mission: MissionOrFleet = LIVE,
    ) -> list[LogbookEntry]:
        """Return a day's entries or the newest `limit`, newest first; or `since`, oldest first."""
        if day is not None:
            return missions.logbook_of(mission).on_day(day, frozenset(kind) if kind else None)
        if since is not None:
            return missions.logbook_of(mission).since(since, frozenset(kind) if kind else None)
        if limit is not None:
            return missions.logbook_of(mission).newest(limit)
        raise HTTPException(422, "Ask for a day, a limit or a start")

    @app.post(
        "/logbook/notes",
        status_code=201,
        responses={422: {"description": "Empty, or correcting an entry that isn't a note"}},
    )
    def add_note(note: NewNote, by: Who, mission: Mission = LIVE) -> LogbookEntry:
        """Save a note; a saved note is never changed, only followed by a correction."""
        try:
            return missions.of(mission, writing=True).logbook.add_note(
                note.text, missions.of(mission, writing=True).now(), note.corrects, by=by
            )
        except NotANote as error:
            raise HTTPException(422, str(error)) from error
