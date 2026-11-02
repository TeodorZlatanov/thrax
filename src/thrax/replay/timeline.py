"""A stretch's timeline: when anyone heard CatSat, and what the database leaves undecoded."""

from datetime import datetime, timedelta

from pydantic import BaseModel

from thrax.replay.satnogs import HeardFrame

DECODED_BEACON_TYPES = frozenset({1, 2, 3, 5, 7, 11})
"""The beacon types CatSat's spacecraft database decodes; keep in step with catsat.xml."""
CATSAT_SATELLITE_ID = 0x029A
SHORTEST_BEACON = 15
"""The CSP header, the beacon header and the first element header's onboard time."""
PASS_GAP = timedelta(minutes=20)
"""A Pass over a station lasts 15 minutes at most: a longer silence starts another."""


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
    heard: list[Heard] = []
    for (observation_id, observer), group in by_observation.items():
        # A SatNOGS observation is one Pass. Frames a station submits itself carry none, so its
        # Passes are told apart by the silence between them.
        in_order = sorted(group, key=lambda each: each.received_at)
        for run in [in_order] if observation_id is not None else _passes(in_order):
            heard.append(
                Heard(
                    observation_id=observation_id,
                    observer=observer,
                    start=run[0].received_at,
                    end=run[-1].received_at,
                    frames=len(run),
                )
            )
    heard.sort(key=lambda each: each.start)
    return Timeline(
        heard=heard,
        not_decoded=not_decoded,
        unreadable=unreadable,
    )


def _passes(frames: list[HeardFrame]) -> list[list[HeardFrame]]:
    """Split one station's Frames, oldest first, wherever they fall silent for a Pass's length."""
    runs: list[list[HeardFrame]] = []
    for frame in frames:
        if runs and frame.received_at - runs[-1][-1].received_at <= PASS_GAP:
            runs[-1].append(frame)
        else:
            runs.append([frame])
    return runs
