"""A stretch's timeline: when anyone heard CatSat, and what the database leaves undecoded."""

from datetime import datetime

from pydantic import BaseModel

from thrax.replay.satnogs import HeardFrame

DECODED_BEACON_TYPES = frozenset({1, 2, 3, 5, 7, 11})
"""The beacon types CatSat's spacecraft database decodes; keep in step with catsat.xml."""
CATSAT_SATELLITE_ID = 0x029A
SHORTEST_BEACON = 15
"""The CSP header, the beacon header and the first element header's onboard time."""


class Heard(BaseModel):
    """One SatNOGS observation: who heard CatSat, from when to when, and how many Frames."""

    observation_id: int | None
    observer: str
    start: datetime
    end: datetime
    frames: int


class Timeline(BaseModel):
    """A stretch's observations in time order, and its Frames the database won't decode."""

    heard: list[Heard]
    not_decoded: int
    """Frames of a beacon type, or a satellite, the database leaves out."""
    unreadable: int
    """Frames too short to hold a beacon's header."""


def timeline(frames: list[HeardFrame]) -> Timeline:
    """Group `frames` by observation, oldest first, and count those the database won't decode."""
    by_observation: dict[tuple[int | None, str], list[HeardFrame]] = {}
    not_decoded = unreadable = 0
    for frame in frames:
        by_observation.setdefault((frame.observation_id, frame.observer), []).append(frame)
        if len(frame.frame) < SHORTEST_BEACON:
            unreadable += 1
        elif frame.frame[5] not in DECODED_BEACON_TYPES or (
            int.from_bytes(frame.frame[7:9]) != CATSAT_SATELLITE_ID
        ):
            not_decoded += 1
    heard: list[Heard] = [
        Heard(
            observation_id=observation_id,
            observer=observer,
            start=min(each.received_at for each in group),
            end=max(each.received_at for each in group),
            frames=len(group),
        )
        for (observation_id, observer), group in by_observation.items()
    ]
    heard.sort(key=lambda each: each.start)
    return Timeline(
        heard=heard,
        not_decoded=not_decoded,
        unreadable=unreadable,
    )
