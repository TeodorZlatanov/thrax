"""Kept CatSat stretches (D32): files in the replay-data volume, one folder per stretch.

A stretch is written once, when its fetch ends. The one change it takes is an element set, asked
of CelesTrak again for a stretch kept without one; otherwise it is only ever deleted.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from thrax.replay.satnogs import HeardFrame

STRETCH_FILE = "stretch.json"
FRAMES_FILE = "frames.jsonl"
OPEN_FILE = "open-stretch.txt"


class Station(BaseModel):
    """A SatNOGS station that heard the stretch, placed by its observer's grid locator."""

    observer: str
    latitude_deg: float | None
    longitude_deg: float | None


class Stretch(BaseModel):
    """A kept stretch of CatSat's Frames: its span, what it holds, and how its fetch ended."""

    id: str
    fetched_at: datetime
    start: datetime
    end: datetime
    frame_count: int
    partial_reason: str | None
    """Why the fetch stopped before the end; None for a whole stretch."""
    element_set: dict | None
    """CatSat's element set from CelesTrak; None when CelesTrak gave none."""
    element_set_asked_at: datetime | None = None
    """When the element set was asked for again, after the fetch; None when the fetch got it."""
    stations: list[Station]


class StretchStore:
    """The stretches in `folder`, newest first."""

    def __init__(self, folder: Path) -> None:
        """Keep stretches under `folder`, which must exist and be writable."""
        self._folder = folder

    def all(self) -> list[Stretch]:
        """Return every kept stretch, the newest fetch first; an unreadable one is skipped."""
        stretches = []
        for path in self._folder.glob(f"*/{STRETCH_FILE}"):
            try:
                stretches.append(Stretch.model_validate_json(path.read_text(encoding="utf-8")))
            except OSError, ValueError:
                continue
        return sorted(stretches, key=lambda stretch: stretch.fetched_at, reverse=True)

    def get(self, stretch_id: str) -> Stretch | None:
        """Return the stretch named `stretch_id`; None when there is none."""
        return next((each for each in self.all() if each.id == stretch_id), None)

    def keep(self, stretch: Stretch, frames: list[HeardFrame]) -> None:
        """Write `stretch` and its frames, in time order.

        The stretch file goes last, so a half-written folder is never listed.
        """
        folder = self._folder / stretch.id
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / FRAMES_FILE).open("w", encoding="utf-8") as lines:
            for frame in frames:
                lines.write(
                    json.dumps(
                        {
                            "frame": frame.frame.hex(),
                            "received_at": frame.received_at.isoformat(),
                            "observation_id": frame.observation_id,
                            "observer": frame.observer,
                        }
                    )
                    + "\n"
                )
        (folder / STRETCH_FILE).write_text(stretch.model_dump_json(indent=1), encoding="utf-8")

    def add_element_set(self, stretch_id: str, element_set: dict, asked_at: datetime) -> Stretch:
        """Keep an element set, asked for at `asked_at`, with a stretch that has none."""
        stretch = self.get(stretch_id)
        if stretch is None or stretch.element_set is not None:
            raise ValueError(f"{stretch_id} isn't a kept stretch without an element set")
        updated = stretch.model_copy(
            update={"element_set": element_set, "element_set_asked_at": asked_at}
        )
        (self._folder / stretch_id / STRETCH_FILE).write_text(
            updated.model_dump_json(indent=1), encoding="utf-8"
        )
        return updated

    def frames(self, stretch_id: str) -> list[HeardFrame]:
        """Return a kept stretch's Frames, in the order they were received."""
        path = self._folder / stretch_id / FRAMES_FILE
        frames = []
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            frames.append(
                HeardFrame(
                    frame=bytes.fromhex(record["frame"]),
                    received_at=datetime.fromisoformat(record["received_at"]),
                    observation_id=record["observation_id"],
                    observer=record["observer"],
                )
            )
        return frames

    def delete(self, stretch_id: str) -> bool:
        """Delete a kept stretch; return whether there was one."""
        folder = self._folder / stretch_id
        if self.get(stretch_id) is None:
            return False
        shutil.rmtree(folder)
        return True

    def open_stretch_id(self) -> str | None:
        """Return the stretch last opened in Yamcs, or None when none is."""
        try:
            return (self._folder / OPEN_FILE).read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def keep_open_stretch_id(self, stretch_id: str | None) -> None:
        """Keep which stretch is open in Yamcs; None when none is."""
        path = self._folder / OPEN_FILE
        if stretch_id is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(stretch_id, encoding="utf-8")
