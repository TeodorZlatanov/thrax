"""HTTP interface of the Simulator."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from thrax.sim.clock import SimClock
from thrax.sim.clock_state import ClockStateStore

SAVE_EVERY = timedelta(seconds=60)

logger = logging.getLogger(__name__)


class ClockReading(BaseModel):
    """One reading of the Sim Clock."""

    utc: str
    day_of_year: int
    mode: Literal["live"]


def create_app(
    *,
    state_folder: Path,
    now: Callable[[], datetime],
    save_every: timedelta = SAVE_EVERY,
) -> FastAPI:
    """Build the Simulator, keeping its clock state in `state_folder` and reading time from `now`.

    On start it reads the saved state and carries on at the current time; while running it saves
    the state every `save_every`, and once more on shutdown.
    """
    clock = SimClock(utc_now=now)
    store = ClockStateStore(state_folder)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        now = clock.now()
        saved = store.load_or_start_fresh(now)
        logger.info("Live Mission resumes; the clock was last saved %s ago", now - saved.saved_at)
        state = replace(saved, saved_at=now)
        store.save(state)

        async def save_periodically() -> None:
            while True:
                await asyncio.sleep(save_every.total_seconds())
                try:
                    store.save(replace(state, saved_at=clock.now()))
                except OSError:
                    # The clock still runs; keep trying, a later save may succeed.
                    logger.exception("Couldn't save the clock state")

        saver = asyncio.create_task(save_periodically())
        try:
            yield
        finally:
            saver.cancel()
            with suppress(asyncio.CancelledError):
                await saver
            store.save(replace(state, saved_at=clock.now()))

    app = FastAPI(title="Thrax Simulator", lifespan=lifespan)

    @app.get("/clock")
    def read_clock() -> ClockReading:
        """Return the current Sim Clock time."""
        current = clock.now()
        return ClockReading(
            utc=current.isoformat(timespec="milliseconds"),
            day_of_year=current.timetuple().tm_yday,
            mode="live",
        )

    return app


app = create_app(
    state_folder=Path(os.environ.get("THRAX_SIM_STATE", "/var/lib/thrax/sim-state")),
    now=lambda: datetime.now(UTC),
)
