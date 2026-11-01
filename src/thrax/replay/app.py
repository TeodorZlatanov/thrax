"""The replay service: fetches and keeps CatSat stretches for the Replay screen (S16)."""

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from threading import Thread

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from thrax.replay.celestrak import CatSatElementSets
from thrax.replay.fetching import ElementSetSource, Fetch, FetchProgress, TelemetrySource
from thrax.replay.satnogs import SatnogsDb
from thrax.replay.stretches import Stretch, StretchStore


class ReplayStatus(BaseModel):
    """What S16 needs before anything is open: whether a SatNOGS token is set."""

    token_set: bool


def create_app(
    *,
    store_folder: Path,
    telemetry: TelemetrySource | None,
    element_sets: ElementSetSource,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    pause: Callable[[float], None] | None = None,
) -> FastAPI:
    """Build the replay service, keeping stretches in `store_folder`.

    `telemetry` is SatNOGS DB with the operator's token; None while no token is set, so no fetch
    can start. `pause` waits between SatNOGS requests; tests hand in one that returns at once.
    """
    store = StretchStore(store_folder)
    fetch = (
        None
        if telemetry is None
        else Fetch(telemetry, element_sets, store, now, pause or time.sleep)
    )
    app = FastAPI(title="Thrax Replay")

    @app.get("/health")
    def health() -> dict[str, str]:
        """Say the service is up."""
        return {"status": "ok"}

    @app.get("/status")
    def status() -> ReplayStatus:
        """Say whether a SatNOGS token is set; never the token itself."""
        return ReplayStatus(token_set=fetch is not None)

    @app.get("/stretches")
    def list_stretches() -> list[Stretch]:
        """Return the kept CatSat stretches, the newest fetch first."""
        return store.all()

    @app.delete("/stretches/{stretch_id}", status_code=204)
    def delete_stretch(stretch_id: str) -> None:
        """Delete a kept stretch and its Frames."""
        if not store.delete(stretch_id):
            raise HTTPException(404, f"No stretch {stretch_id}")

    @app.get("/fetch")
    def fetch_progress() -> FetchProgress:
        """Return the current or last fetch's progress."""
        return FetchProgress(state="idle") if fetch is None else fetch.progress

    @app.post("/fetch", status_code=202)
    def start_fetch() -> FetchProgress:
        """Start fetching the last 14 days of CatSat, unless no token is set or one is running."""
        if fetch is None:
            raise HTTPException(409, "No SatNOGS DB token: add THRAX_SATNOGS_TOKEN to .env")
        if not fetch.claim():
            raise HTTPException(409, "A fetch is already running")
        # The fetch waits 10 s between pages for minutes, so it runs on a thread of its own,
        # outliving the request that started it.
        Thread(target=fetch.run, name="catsat-fetch", daemon=True).start()
        return fetch.progress

    return app


_token = os.environ.get("THRAX_SATNOGS_TOKEN", "").strip()
app = create_app(
    store_folder=Path(os.environ.get("THRAX_REPLAY_DATA", "/var/lib/thrax/replay-data")),
    telemetry=SatnogsDb(_token) if _token else None,
    element_sets=CatSatElementSets(),
)
