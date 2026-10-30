"""HTTP interface of the ops service: the Logbook, kept in PostgreSQL."""

import logging
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from thrax.ops.database import upgrade_schema
from thrax.ops.logbook import NEWEST_AT_MOST, EntryKind, Logbook, LogbookEntry, NotANote

logger = logging.getLogger(__name__)


class NewNote(BaseModel):
    """A note the Operator writes; `corrects` names the note it puts right, if any."""

    text: str = Field(min_length=1)
    corrects: int | None = None


def create_app(
    *,
    database_url: str,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> FastAPI:
    """Build the ops service on the PostgreSQL at `database_url`, upgrading its schema at start.

    `now` times the Operator's notes. The Live Mission's Sim Clock runs at real time, so the
    service's own UTC clock is the Sim Clock's time.
    """
    pool = ConnectionPool(database_url, open=False)
    logbook = Logbook(pool)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        upgrade_schema(database_url)
        pool.open(wait=True)
        try:
            yield
        finally:
            pool.close()

    app = FastAPI(title="Thrax ops", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report that the service is up."""
        return {"status": "ok"}

    @app.get("/logbook", responses={422: {"description": "Neither a day nor a limit"}})
    def read_logbook(
        day: date | None = None,
        kind: Annotated[list[EntryKind] | None, Query()] = None,
        limit: Annotated[int | None, Query(ge=1, le=NEWEST_AT_MOST)] = None,
    ) -> list[LogbookEntry]:
        """Return a UTC day's entries, or the newest `limit` across days, newest first."""
        if day is not None:
            return logbook.on_day(day, frozenset(kind) if kind else None)
        if limit is not None:
            return logbook.newest(limit)
        raise HTTPException(422, "Ask for a day or a limit")

    @app.post(
        "/logbook/notes",
        status_code=201,
        responses={422: {"description": "Empty, or correcting an entry that isn't a note"}},
    )
    def add_note(note: NewNote) -> LogbookEntry:
        """Save a note; a saved note is never changed, only followed by a correction."""
        try:
            return logbook.add_note(note.text, now(), note.corrects)
        except NotANote as error:
            raise HTTPException(422, str(error)) from error

    return app


app = create_app(database_url=os.environ.get("THRAX_DATABASE_URL", ""))
