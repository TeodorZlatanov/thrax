"""Opening a Replay: clearing its Yamcs instance, filling it, and making its replay processor.

A CatSat stretch goes in as Frames.

Each Frame goes as one UDP datagram behind 8 octets of its SatNOGS reception time, in
milliseconds since 1970, for the CatSat preprocessor to take off. The datagrams are paced so
Yamcs's link takes them all.
"""

import logging
import socket
import struct
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Literal, Protocol

import httpx2
from pydantic import BaseModel

from thrax.replay.playhead import PlayheadUnavailable, ReplayProcessor
from thrax.replay.satnogs import HeardFrame
from thrax.replay.stretches import StretchStore

logger = logging.getLogger(__name__)

# The tables a stretch fills; the rest of the instance's archive isn't a stretch's.
_STRETCH_TABLES = ("tm", "pp", "events")

FRAMES_PER_BURST = 50
BURST_GAP_S = 0.05
"""1000 datagrams a second at most: well inside what Yamcs's UDP link takes without loss."""


ReplayKind = Literal["catsat", "esa"]
"""A CatSat stretch from SatNOGS, or a week of ESA-ADB Mission 2."""


class OpenProgress(BaseModel):
    """Which Replay is open, or opening, and how far its Frames or values have gone to Yamcs."""

    state: Literal["none", "opening", "open", "failed"]
    kind: ReplayKind | None = None
    replay_id: str | None = None
    """The stretch's id, or the week's first day."""
    step: Literal["reading", "sending"] | None = None
    """Reading the dataset (an ESA week's channels), or sending to Yamcs; `sent` counts either."""
    sent: int = 0
    total: int = 0
    reason: str | None = None


class ReplayArchive(Protocol):
    """Replay's Yamcs instance as the opening sees it."""

    def clear(self) -> None:
        """Empty what the last open stretch left; raises ReplayArchiveUnavailable."""
        ...

    def send(self, frames: list[HeardFrame], pause: Callable[[float], None]) -> None:
        """Send `frames` in order, each behind its reception time; `pause` paces them."""
        ...


class ReplayArchiveUnavailable(Exception):
    """Yamcs couldn't be cleared or reached; the message says why."""


class YamcsReplayArchive:
    """The thrax-replay instance of the Yamcs at `base_url`, and its CatSat link at `frames_to`."""

    def __init__(
        self,
        base_url: str,
        instance: str,
        frames_to: tuple[str, int],
        *,
        timeout_s: float = 30.0,
    ) -> None:
        """Clear `instance` through Yamcs's API and send its Frames to `frames_to`."""
        self._base_url = base_url.rstrip("/")
        self._instance = instance
        self._frames_to = frames_to
        self._timeout_s = timeout_s

    def clear(self) -> None:
        """Delete the last stretch's packets and values, then restart the instance afresh."""
        clear_instance(self._base_url, self._instance, _STRETCH_TABLES, self._timeout_s)

    def send(self, frames: list[HeardFrame], pause: Callable[[float], None]) -> None:
        """Send every Frame, in order, in bursts of 50 with a short pause between."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            for index, frame in enumerate(frames):
                prefix = struct.pack(">q", int(frame.received_at.timestamp() * 1000))
                sender.sendto(prefix + frame.frame, self._frames_to)
                if (index + 1) % FRAMES_PER_BURST == 0:
                    pause(BURST_GAP_S)


def clear_instance(
    base_url: str,
    instance: str,
    tables: tuple[str, ...],
    timeout_s: float,
    client: httpx2.Client | None = None,
) -> None:
    """Delete a Replay instance's `tables` and parameter archive, then restart it afresh.

    Raises ReplayArchiveUnavailable when Yamcs can't be reached or doesn't come back up.
    """
    api = f"{base_url.rstrip('/')}/api"
    http = client or httpx2.Client(timeout=timeout_s)
    try:
        for table in tables:
            http.post(
                f"{api}/archive/{instance}:executeSql",
                json={"statement": f"delete from {table}"},
            ).raise_for_status()
        for path in (f"archive/{instance}/parameterArchive:purge", f"instances/{instance}:restart"):
            http.post(f"{api}/{path}").raise_for_status()
        deadline = time.monotonic() + 60
        while True:
            response = http.get(f"{api}/instances/{instance}")
            response.raise_for_status()
            if response.json().get("state") == "RUNNING":
                return
            if time.monotonic() > deadline:
                raise ReplayArchiveUnavailable(f"{instance} didn't come back up")
            time.sleep(0.5)
    except httpx2.HTTPError as error:
        raise ReplayArchiveUnavailable(f"Yamcs can't be reached ({error})") from error


type Report = Callable[[Literal["reading", "sending"], int, int], None]
"""Opening's progress: the step, how many done, and of how many."""


class ReplaySource(Protocol):
    """One kind of Replay: its Yamcs instance, filled when it opens, and its replay processor."""

    kind: ReplayKind
    processor: ReplayProcessor

    def span(self, replay_id: str) -> tuple[datetime, datetime] | None:
        """Return the Replay's start and end; None when there is no such Replay."""
        ...

    def fill(self, replay_id: str, report: Report) -> None:
        """Clear the instance and fill it, reporting (step, done, total) as it goes.

        Raises ReplayArchiveUnavailable or OSError.
        """
        ...


class CatSatSource:
    """CatSat's kept stretches, sent as Frames into the thrax-replay instance."""

    kind: ReplayKind = "catsat"

    def __init__(
        self,
        store: StretchStore,
        archive: ReplayArchive,
        processor: ReplayProcessor,
        pause: Callable[[float], None],
    ) -> None:
        """Open stretches from `store` into `archive`, to be played on `processor`."""
        self._store = store
        self._archive = archive
        self.processor = processor
        self._pause = pause

    def span(self, replay_id: str) -> tuple[datetime, datetime] | None:
        """Return the kept stretch's start and end."""
        stretch = self._store.get(replay_id)
        return None if stretch is None else (stretch.start, stretch.end)

    def fill(self, replay_id: str, report: Report) -> None:
        """Clear thrax-replay, then send the stretch's Frames in the order they were received."""
        frames = self._store.frames(replay_id)
        report("sending", 0, len(frames))
        self._archive.clear()
        self._archive.send(frames, self._pause)
        report("sending", len(frames), len(frames))


OPEN_FILE = "open-replay.json"


class Opening:
    """Opens one Replay at a time, of any kind; the caller runs `run` on a thread of its own."""

    def __init__(self, sources: list[ReplaySource], kept_in: Path) -> None:
        """Open Replays from `sources`, keeping which is open in the folder `kept_in`."""
        self._sources = {source.kind: source for source in sources}
        self._kept = kept_in / OPEN_FILE
        self._lock = Lock()
        self._progress = OpenProgress(state="none")
        # Yamcs keeps an open Replay's processor across a restart of this service, so which
        # Replay is open is kept too.
        try:
            kept = OpenProgress.model_validate_json(self._kept.read_text(encoding="utf-8"))
        except OSError, ValueError:
            kept = None
        # Its span is checked when it is played, not here: an ESA week's dataset is still being
        # checked when the service starts.
        if kept is not None and kept.kind in self._sources and kept.replay_id is not None:
            self._progress = OpenProgress(state="open", kind=kept.kind, replay_id=kept.replay_id)

    @property
    def progress(self) -> OpenProgress:
        """Return which Replay is open, or opening, and how far it has gone."""
        with self._lock:
            return self._progress

    def claim(self, kind: ReplayKind, replay_id: str) -> bool:
        """Mark a Replay as opening; return False while another is still opening."""
        with self._lock:
            if self._progress.state == "opening":
                return False
            self._progress = OpenProgress(state="opening", kind=kind, replay_id=replay_id)
            return True

    def run(self) -> None:
        """Close every processor, fill the claimed Replay's instance, and make its processor."""
        progress = self.progress
        assert progress.kind is not None and progress.replay_id is not None, "run follows a claim"
        source = self._sources[progress.kind]
        span = source.span(progress.replay_id)
        assert span is not None, "run follows a claim of a Replay that exists"
        try:
            # One Replay plays at a time, whatever its kind.
            for each in self._sources.values():
                each.processor.delete()
            self._keep(None)
            source.fill(
                progress.replay_id,
                lambda step, sent, total: self._set(step=step, sent=sent, total=total),
            )
            source.processor.create(*span)
        except (ReplayArchiveUnavailable, PlayheadUnavailable, OSError) as error:
            logger.warning("Replay %s couldn't be opened: %s", progress.replay_id, error)
            self._set(state="failed", reason=str(error))
            return
        self._keep(progress)
        self._set(state="open")

    def close(self, kind: ReplayKind, replay_id: str) -> None:
        """Close a Replay if it is the one open: its processor goes, and nothing is open."""
        with self._lock:
            progress = self._progress
            if (progress.kind, progress.replay_id) != (kind, replay_id) or (
                progress.state == "opening"
            ):
                return
            self._progress = OpenProgress(state="none")
        self._keep(None)
        self._sources[kind].processor.delete()

    def open_replay(self) -> tuple[ReplaySource, datetime, datetime] | None:
        """Return the open, playable Replay's source and span; None while none is."""
        progress = self.progress
        if progress.state != "open" or progress.kind is None or progress.replay_id is None:
            return None
        source = self._sources[progress.kind]
        span = source.span(progress.replay_id)
        return None if span is None else (source, *span)

    def _keep(self, progress: OpenProgress | None) -> None:
        if progress is None:
            self._kept.unlink(missing_ok=True)
        else:
            self._kept.write_text(
                progress.model_dump_json(include={"state", "kind", "replay_id"}), encoding="utf-8"
            )

    def _set(self, **update: object) -> None:
        with self._lock:
            self._progress = self._progress.model_copy(update=update)
