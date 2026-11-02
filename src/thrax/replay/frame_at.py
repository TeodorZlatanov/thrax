"""The Frame at the playhead: the last one CatSat sent by a moment, and how it came down."""

import struct
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel

from thrax.replay.satnogs import HeardFrame
from thrax.replay.timeline import CATSAT_SATELLITE_ID, SHORTEST_BEACON

CLOCK_SLACK = timedelta(days=1)
"""How far outside its stretch a Frame's onboard time may fall and still count: past it, CatSat's
clock was reset or the Frame was garbled."""


class FrameAt(BaseModel):
    """A Frame by CatSat's onboard time, with when and by whom SatNOGS says it was heard."""

    onboard_at: datetime
    received_at: datetime
    observer: str
    beacon_type: int


def onboard_time(frame: bytes) -> datetime | None:
    """The beacon's own Unix seconds, in its first element header; None for no CatSat beacon."""
    if len(frame) < SHORTEST_BEACON or struct.unpack(">H", frame[7:9])[0] != CATSAT_SATELLITE_ID:
        return None
    return datetime.fromtimestamp(struct.unpack(">I", frame[11:15])[0], tz=UTC)


def frame_at(
    frames: list[HeardFrame], at: datetime, start: datetime, end: datetime
) -> FrameAt | None:
    """Return the Frame with the latest onboard time at or before `at`; None before the first.

    Several stations often hear one beacon: the first to hear it is the one returned. Frames whose
    onboard time falls a day outside the stretch from `start` to `end` are left out.
    """
    best: FrameAt | None = None
    for frame in frames:
        onboard_at = onboard_time(frame.frame)
        if (
            onboard_at is None
            or onboard_at > at
            or not start - CLOCK_SLACK <= onboard_at <= end + CLOCK_SLACK
        ):
            continue
        if best is None or (onboard_at, -frame.received_at.timestamp()) > (
            best.onboard_at,
            -best.received_at.timestamp(),
        ):
            best = FrameAt(
                onboard_at=onboard_at,
                received_at=frame.received_at,
                observer=frame.observer,
                beacon_type=frame.frame[5],
            )
    return best
