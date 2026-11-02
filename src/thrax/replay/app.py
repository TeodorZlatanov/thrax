"""The replay service: fetches and keeps CatSat stretches for the Replay screen (S16)."""

import os
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from threading import Thread

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

from thrax.astro.propagation import PropagationError
from thrax.replay.celestrak import CatSatElementSets, CelesTrakUnavailable
from thrax.replay.esa_dataset import DatasetRefused, DatasetState, EsaDataset, Label
from thrax.replay.esa_source import EsaSource
from thrax.replay.esa_values import YamcsEsaValues
from thrax.replay.fetching import ElementSetSource, Fetch, FetchProgress, TelemetrySource
from thrax.replay.frame_at import FrameAt, frame_at
from thrax.replay.opening import (
    CatSatSource,
    Opening,
    OpenProgress,
    ReplayArchive,
    YamcsReplayArchive,
)
from thrax.replay.orbit import CatSatTrack, NoOrbit, catsat_track
from thrax.replay.playhead import (
    Playhead,
    PlayheadUnavailable,
    ReplayProcessor,
    Speed,
    YamcsReplayProcessor,
)
from thrax.replay.satnogs import SatnogsDb
from thrax.replay.stretches import Stretch, StretchStore
from thrax.replay.timeline import Timeline, timeline


class ReplayStatus(BaseModel):
    """What S16 needs before anything is open: whether a SatNOGS token is set."""

    token_set: bool


class PlayheadChange(BaseModel):
    """What the Operator changed: play or pause, the speed, or where the playhead is."""

    model_config = ConfigDict(extra="forbid")

    playing: bool | None = None
    speed: Speed | None = None
    at: datetime | None = None


def create_app(
    *,
    store_folder: Path,
    telemetry: TelemetrySource | None,
    element_sets: ElementSetSource,
    archive: ReplayArchive,
    processor: ReplayProcessor,
    esa: EsaSource | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    pause: Callable[[float], None] | None = None,
) -> FastAPI:
    """Build the replay service, keeping stretches in `store_folder`.

    `telemetry` is SatNOGS DB with the operator's token; None while no token is set, so no fetch
    can start. An opened stretch goes into `archive`, Replay's Yamcs instance, and plays on
    `processor`, a replay processor there. `esa` opens ESA-ADB Mission 2's weeks; None leaves it
    missing. `pause` waits
    between SatNOGS requests and between bursts of Frames; tests hand in one that returns at once.
    """
    store = StretchStore(store_folder)
    fetch = (
        None
        if telemetry is None
        else Fetch(telemetry, element_sets, store, now, pause or time.sleep)
    )
    catsat = CatSatSource(store, archive, processor, pause or time.sleep)
    opening = Opening([catsat] if esa is None else [catsat, esa], kept_in=store_folder)
    if esa is not None:
        # Hashing 4.1 GB and reading every channel takes minutes the first time.
        Thread(target=esa.dataset.check, name="esa-check", daemon=True).start()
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
        if store.get(stretch_id) is None:
            raise HTTPException(404, f"No stretch {stretch_id}")
        try:
            opening.close("catsat", stretch_id)
        except PlayheadUnavailable as error:
            raise HTTPException(503, str(error)) from error
        store.delete(stretch_id)

    @app.get("/stretches/{stretch_id}/timeline")
    def stretch_timeline(stretch_id: str) -> Timeline:
        """Return when anyone heard CatSat in the stretch, and what won't be decoded."""
        if store.get(stretch_id) is None:
            raise HTTPException(404, f"No stretch {stretch_id}")
        return timeline(store.frames(stretch_id))

    @app.get("/stretches/{stretch_id}/frame")
    def stretch_frame_at(stretch_id: str, at: datetime) -> FrameAt | None:
        """Return the last Frame CatSat sent at or before `at`, by its onboard time."""
        stretch = store.get(stretch_id)
        if stretch is None:
            raise HTTPException(404, f"No stretch {stretch_id}")
        return frame_at(store.frames(stretch_id), at, stretch.start, stretch.end)

    @app.get("/stretches/{stretch_id}/orbit")
    def stretch_orbit(stretch_id: str, at: datetime) -> CatSatTrack | NoOrbit:
        """Return CatSat's track, ring and eclipses around `at`, from the stretch's element set."""
        stretch = store.get(stretch_id)
        if stretch is None:
            raise HTTPException(404, f"No stretch {stretch_id}")
        if stretch.element_set is None:
            return NoOrbit()
        try:
            return catsat_track(stretch.element_set, at)
        except PropagationError as error:
            raise HTTPException(503, str(error)) from error

    @app.post("/stretches/{stretch_id}/element-set")
    def ask_celestrak_again(stretch_id: str) -> Stretch:
        """Ask CelesTrak once for CatSat's newest element set, for a stretch kept without one."""
        stretch = store.get(stretch_id)
        if stretch is None:
            raise HTTPException(404, f"No stretch {stretch_id}")
        if stretch.element_set is not None:
            raise HTTPException(409, "The stretch already has an element set")
        try:
            element_set = element_sets.newest()
        except CelesTrakUnavailable as error:
            raise HTTPException(503, str(error)) from error
        return store.add_element_set(stretch_id, element_set, now())

    @app.post("/stretches/{stretch_id}/open", status_code=202)
    def open_stretch(stretch_id: str) -> OpenProgress:
        """Open a kept stretch: clear Replay's Yamcs instance, then send it the Frames."""
        if store.get(stretch_id) is None:
            raise HTTPException(404, f"No stretch {stretch_id}")
        if not opening.claim("catsat", stretch_id):
            raise HTTPException(409, "A stretch is already opening")
        Thread(target=opening.run, name="stretch-open", daemon=True).start()
        return opening.progress

    @app.get("/open")
    def open_progress() -> OpenProgress:
        """Return which stretch is open, or opening, and how far its Frames have gone."""
        return opening.progress

    @app.get("/playhead")
    def playhead() -> Playhead:
        """Return where the open Replay is; `none` while nothing is open."""
        open_replay = opening.open_replay()
        if open_replay is None:
            return Playhead(state="none")
        source, _, _ = open_replay
        try:
            return source.processor.playhead()
        except PlayheadUnavailable as error:
            raise HTTPException(503, str(error)) from error

    @app.patch("/playhead")
    def change_playhead(change: PlayheadChange) -> Playhead:
        """Play, pause, change the speed or move the playhead within the open Replay."""
        open_replay = opening.open_replay()
        if open_replay is None:
            raise HTTPException(409, "Nothing is open")
        source, start, end = open_replay
        played = source.processor
        if change.at is not None and not start <= change.at <= end:
            raise HTTPException(422, "The playhead can't leave the open Replay")
        try:
            if change.speed is not None:
                played.set_speed(change.speed)
            if change.at is not None:
                playing = change.playing
                if playing is None:
                    playing = played.playhead().state == "playing"
                played.seek(change.at, playing=playing)
            elif change.playing is True:
                played.play()
            elif change.playing is False:
                played.pause()
            return played.playhead()
        except PlayheadUnavailable as error:
            raise HTTPException(503, str(error)) from error

    @app.get("/esa")
    def esa_state() -> DatasetState:
        """Return whether ESA-ADB Mission 2 is there and trusted, and its weeks."""
        return DatasetState(state="missing") if esa is None else esa.dataset.state

    @app.post("/esa/weeks/{week}/open", status_code=202)
    def open_week(week: date) -> OpenProgress:
        """Open a Mission 2 week: read its channels and set their values in thrax-replay-esa."""
        if esa is None or esa.span(week.isoformat()) is None:
            raise HTTPException(404, f"No Mission 2 week of {week}")
        if not opening.claim("esa", week.isoformat()):
            raise HTTPException(409, "A Replay is already opening")
        Thread(target=opening.run, name="week-open", daemon=True).start()
        return opening.progress

    @app.get("/esa/weeks/{week}/timeline")
    def week_timeline(week: date) -> Timeline:
        """Return where the week has data, once it has been opened."""
        coverage = None if esa is None else esa.dataset.coverage(week)
        if coverage is None:
            raise HTTPException(404, f"The week of {week} hasn't been opened")
        return coverage

    @app.get("/truth/esa-weeks/{week}/labels")
    def week_labels(week: date) -> list[Label]:
        """Return ESA's labels for a week, cut at its edges: for ops alone, at Reveal.

        Caddy never routes /truth/, so the browser can't reach it.
        """
        if esa is None or esa.span(week.isoformat()) is None:
            raise HTTPException(404, f"No Mission 2 week of {week}")
        try:
            return esa.dataset.labels(week)
        except (DatasetRefused, OSError, KeyError, ValueError) as error:
            raise HTTPException(503, f"Mission 2's labels can't be read ({error})") from error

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
_yamcs_url = os.environ.get("THRAX_YAMCS_URL", "http://yamcs:8090/yamcs")
_instance = os.environ.get("THRAX_REPLAY_INSTANCE", "thrax-replay")
_esa_instance = os.environ.get("THRAX_REPLAY_ESA_INSTANCE", "thrax-replay-esa")
_store_folder = Path(os.environ.get("THRAX_REPLAY_DATA", "/var/lib/thrax/replay-data"))
app = create_app(
    store_folder=_store_folder,
    telemetry=SatnogsDb(_token) if _token else None,
    element_sets=CatSatElementSets(),
    processor=YamcsReplayProcessor(_yamcs_url, _instance),
    esa=EsaSource(
        EsaDataset(Path(os.environ.get("THRAX_ESA_ADB", "/data/esa-adb")), kept_in=_store_folder),
        YamcsEsaValues(_yamcs_url, _esa_instance),
        YamcsReplayProcessor(_yamcs_url, _esa_instance),
    ),
    archive=YamcsReplayArchive(
        _yamcs_url,
        _instance,
        (
            os.environ.get("THRAX_YAMCS_HOST", "yamcs"),
            int(os.environ.get("THRAX_REPLAY_PORT", "10040")),
        ),
    ),
)
