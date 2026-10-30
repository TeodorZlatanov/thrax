"""HTTP interface of the ops service: the Logbook, kept in PostgreSQL."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from thrax.ops.alarm_entries import AlarmWatcher
from thrax.ops.command_entries import CommandWatcher
from thrax.ops.database import upgrade_schema
from thrax.ops.event_alarms import EventWatcher
from thrax.ops.flight_dynamics_client import FlightDynamicsClient, FlightDynamicsSource
from thrax.ops.logbook import NEWEST_AT_MOST, EntryKind, Logbook, LogbookEntry, NotANote
from thrax.ops.mode_entries import ModeWatcher
from thrax.ops.pass_entries import PassWatcher
from thrax.ops.stations_client import StationsClient, StationsSource
from thrax.ops.yamcs_client import YamcsClient, YamcsSource

CONTACT_EVERY_S = 5.0
PASSES_EVERY_S = 30.0
COMMANDS_EVERY_S = 5.0
MODES_EVERY_S = 60.0
ALARMS_EVERY_S = 5.0
ELEMENT_SET_EVERY_S = 300.0

logger = logging.getLogger(__name__)


class NewNote(BaseModel):
    """A note the Operator writes; `corrects` names the note it puts right, if any."""

    text: str = Field(min_length=1)
    corrects: int | None = None


async def _every(seconds: float, check: Callable[[], None]) -> None:
    """Run `check` every `seconds`, off the event loop; a failure is logged and tried again."""
    while True:
        try:
            await asyncio.to_thread(check)
        except Exception:
            logger.exception("A Logbook check failed; it runs again in %s s", seconds)
        await asyncio.sleep(seconds)


def create_app(
    *,
    database_url: str,
    stations: StationsSource,
    flight_dynamics: FlightDynamicsSource,
    yamcs: YamcsSource,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    contact_every_s: float = CONTACT_EVERY_S,
    passes_every_s: float = PASSES_EVERY_S,
    commands_every_s: float = COMMANDS_EVERY_S,
    modes_every_s: float = MODES_EVERY_S,
    alarms_every_s: float = ALARMS_EVERY_S,
    element_set_every_s: float = ELEMENT_SET_EVERY_S,
) -> FastAPI:
    """Build the ops service on the PostgreSQL at `database_url`, upgrading its schema at start.

    While it runs, it writes the Logbook's pass entries from `stations`, every `contact_every_s`
    for AOS and every `passes_every_s` for the pass log, and its Command entries from `yamcs`'s
    command history every `commands_every_s`, and its mode entries from the Mode's and the ADCS
    mode's value ranges every `modes_every_s`, and its alarm entries from Yamcs's alarm archive
    every `alarms_every_s`. It posts the events that raise alarms Yamcs can't raise itself: the
    stations Offline and each failed Command, checked with contact and the command history, and
    the element set stale from `flight_dynamics`, every `element_set_every_s`. `now` times the
    Operator's notes. The Live Mission's Sim Clock runs at real time, so the service's own UTC
    clock is the Sim Clock's.
    """
    pool = ConnectionPool(database_url, open=False)
    logbook = Logbook(pool)
    passes = PassWatcher(stations, logbook)
    commands = CommandWatcher(yamcs, logbook, now)
    modes = ModeWatcher(yamcs, logbook, now)
    alarms = AlarmWatcher(yamcs, logbook, now)
    events = EventWatcher(stations, flight_dynamics, yamcs, now)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        upgrade_schema(database_url)
        pool.open(wait=True)
        watchers = [
            asyncio.create_task(_every(contact_every_s, passes.check_contact)),
            asyncio.create_task(_every(passes_every_s, passes.check_passes)),
            asyncio.create_task(_every(commands_every_s, commands.check)),
            asyncio.create_task(_every(modes_every_s, modes.check)),
            asyncio.create_task(_every(alarms_every_s, alarms.check)),
            asyncio.create_task(_every(contact_every_s, events.check_stations)),
            asyncio.create_task(_every(commands_every_s, events.check_commands)),
            asyncio.create_task(_every(element_set_every_s, events.check_element_set)),
        ]
        try:
            yield
        finally:
            for watcher in watchers:
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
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


app = create_app(
    database_url=os.environ.get("THRAX_DATABASE_URL", ""),
    stations=StationsClient(os.environ.get("THRAX_STATIONS_URL", "http://stations:8003")),
    flight_dynamics=FlightDynamicsClient(
        os.environ.get("THRAX_FLIGHT_DYNAMICS_URL", "http://flight_dynamics:8002")
    ),
    yamcs=YamcsClient(os.environ.get("THRAX_YAMCS_URL", "http://yamcs:8090/yamcs")),
)
