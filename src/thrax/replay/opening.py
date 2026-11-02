"""Opening a kept stretch: clearing Replay's Yamcs instance, then sending it the stretch's Frames.

Each Frame goes as one UDP datagram behind 8 octets of its SatNOGS reception time, in
milliseconds since 1970, for the CatSat preprocessor to take off. The datagrams are paced so
Yamcs's link takes them all.
"""

import logging
import socket
import struct
import time
from collections.abc import Callable
from threading import Lock
from typing import Literal, Protocol

import httpx2
from pydantic import BaseModel

from thrax.replay.playhead import PlayheadUnavailable, ReplayProcessor
from thrax.replay.satnogs import HeardFrame
from thrax.replay.stretches import Stretch, StretchStore

logger = logging.getLogger(__name__)

# The tables a stretch fills; the rest of the instance's archive isn't a stretch's.
_STRETCH_TABLES = ("tm", "pp", "events")

FRAMES_PER_BURST = 50
BURST_GAP_S = 0.05
"""1000 datagrams a second at most: well inside what Yamcs's UDP link takes without loss."""


class OpenProgress(BaseModel):
    """Which stretch is open, and how far its Frames have gone to Yamcs."""

    state: Literal["none", "opening", "open", "failed"]
    stretch_id: str | None = None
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
        try:
            for table in _STRETCH_TABLES:
                self._post(
                    f"archive/{self._instance}:executeSql", {"statement": f"delete from {table}"}
                )
            self._post(f"archive/{self._instance}/parameterArchive:purge")
            self._post(f"instances/{self._instance}:restart")
            deadline = time.monotonic() + 60
            while self._state() != "RUNNING":
                if time.monotonic() > deadline:
                    raise ReplayArchiveUnavailable(f"{self._instance} didn't come back up")
                time.sleep(0.5)
        except httpx2.HTTPError as error:
            raise ReplayArchiveUnavailable(f"Yamcs can't be reached ({error})") from error

    def send(self, frames: list[HeardFrame], pause: Callable[[float], None]) -> None:
        """Send every Frame, in order, in bursts of 50 with a short pause between."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
            for index, frame in enumerate(frames):
                prefix = struct.pack(">q", int(frame.received_at.timestamp() * 1000))
                sender.sendto(prefix + frame.frame, self._frames_to)
                if (index + 1) % FRAMES_PER_BURST == 0:
                    pause(BURST_GAP_S)

    def _post(self, path: str, body: dict | None = None) -> None:
        response = httpx2.post(f"{self._base_url}/api/{path}", json=body, timeout=self._timeout_s)
        response.raise_for_status()

    def _state(self) -> str:
        response = httpx2.get(
            f"{self._base_url}/api/instances/{self._instance}", timeout=self._timeout_s
        )
        response.raise_for_status()
        return str(response.json().get("state"))


class Opening:
    """Opens one stretch at a time; the caller runs `run` on a thread of its own."""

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
        self._processor = processor
        self._pause = pause
        self._lock = Lock()
        self._progress = OpenProgress(state="none")
        # Yamcs keeps an open stretch's processor across a restart of this service, so the open
        # stretch is kept too, beside the stretches.
        kept = store.open_stretch_id()
        if kept is not None and store.get(kept) is not None:
            self._progress = OpenProgress(state="open", stretch_id=kept)

    @property
    def progress(self) -> OpenProgress:
        """Return which stretch is open, or opening, and how far it has gone."""
        with self._lock:
            return self._progress

    def claim(self, stretch_id: str) -> bool:
        """Mark `stretch_id` as opening; return False while another is still opening."""
        with self._lock:
            if self._progress.state == "opening":
                return False
            self._progress = OpenProgress(state="opening", stretch_id=stretch_id)
            return True

    def run(self) -> None:
        """Clear Replay's instance, send it the claimed stretch's Frames, and make its processor."""
        stretch_id = self.progress.stretch_id
        stretch = None if stretch_id is None else self._store.get(stretch_id)
        assert stretch is not None, "run follows a successful claim of a kept stretch"
        try:
            frames = self._store.frames(stretch.id)
            self._set(total=len(frames))
            self._processor.delete()
            self._store.keep_open_stretch_id(None)
            self._archive.clear()
            self._archive.send(frames, self._pause)
            self._processor.create(stretch.start, stretch.end)
        except (ReplayArchiveUnavailable, PlayheadUnavailable, OSError) as error:
            logger.warning("Stretch %s couldn't be opened: %s", stretch_id, error)
            self._set(state="failed", reason=str(error))
            return
        self._store.keep_open_stretch_id(stretch.id)
        self._set(state="open", sent=len(frames))

    def close(self, stretch_id: str) -> None:
        """Close `stretch_id` if it is the one open: its processor goes, and nothing is open."""
        with self._lock:
            if self._progress.stretch_id != stretch_id or self._progress.state == "opening":
                return
            self._progress = OpenProgress(state="none")
        self._store.keep_open_stretch_id(None)
        self._processor.delete()

    def open_stretch(self) -> Stretch | None:
        """Return the stretch that is open and playable; None while none is."""
        progress = self.progress
        if progress.state != "open" or progress.stretch_id is None:
            return None
        return self._store.get(progress.stretch_id)

    def _set(self, **update: object) -> None:
        with self._lock:
            self._progress = self._progress.model_copy(update=update)
