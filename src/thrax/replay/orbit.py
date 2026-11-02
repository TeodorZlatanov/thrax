"""CatSat's orbit around the playhead, from a stretch's element set, in the shape S1's globe reads.

The track spans one orbit either side of the playhead, as S1's does. CatSat is low and decaying,
so the further the playhead is from the element set's epoch, the further this drifts from where
CatSat really was.
"""

from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel

from thrax.astro.eclipse import find_eclipses
from thrax.astro.ground_track import ground_track, orbit_path
from thrax.astro.propagation import Orbit
from thrax.astro.sun import subsolar_point

TRACK_STEP = timedelta(seconds=30)


class TrackPoint(BaseModel):
    """A point of the ground track: where CatSat is overhead at that time."""

    utc: datetime
    latitude_deg: float
    longitude_deg: float


class OrbitPathPoint(BaseModel):
    """A point of the orbit's ring, with the Earth held still at the playhead."""

    latitude_deg: float
    longitude_deg: float
    altitude_km: float


class EclipseSummary(BaseModel):
    """One eclipse over the track's span, cut at its ends."""

    entry: datetime
    exit: datetime
    duration_s: float


class CatSatTrack(BaseModel):
    """CatSat around the playhead: its track, ring, eclipses, where it is, and where the Sun is."""

    kind: Literal["track"] = "track"
    computed_for_utc: datetime
    element_set_epoch: datetime
    step_s: int
    ground_track: list[TrackPoint]
    orbit_path: list[OrbitPathPoint]
    eclipses: list[EclipseSummary]
    position: OrbitPathPoint
    subsolar_latitude_deg: float
    subsolar_longitude_deg: float


class NoOrbit(BaseModel):
    """A stretch kept without an element set: there is nothing to draw until CelesTrak gives one."""

    kind: Literal["no_orbit"] = "no_orbit"


def catsat_track(element_set: dict, at: datetime) -> CatSatTrack:
    """Return CatSat's track around `at`; raises PropagationError when SGP4 fails there."""
    orbit = Orbit(element_set)
    steps_per_orbit = int(orbit.period() / TRACK_STEP)
    times = [at + TRACK_STEP * k for k in range(-steps_per_orbit, steps_per_orbit + 1)]
    under = ground_track(orbit, times)
    [here] = ground_track(orbit, [at])
    sun = subsolar_point(at)
    return CatSatTrack(
        computed_for_utc=at,
        element_set_epoch=datetime.fromisoformat(f"{element_set['EPOCH']}+00:00"),
        step_s=int(TRACK_STEP.total_seconds()),
        ground_track=[
            TrackPoint(utc=when, latitude_deg=point.latitude_deg, longitude_deg=point.longitude_deg)
            for when, point in zip(times, under, strict=True)
        ],
        orbit_path=[
            OrbitPathPoint(
                latitude_deg=point.latitude_deg,
                longitude_deg=point.longitude_deg,
                altitude_km=point.altitude_km,
            )
            for point in orbit_path(orbit, at=at, step=TRACK_STEP)
        ],
        eclipses=[
            EclipseSummary(
                entry=each.entry,
                exit=each.exit,
                duration_s=(each.exit - each.entry).total_seconds(),
            )
            for each in find_eclipses(orbit, start=times[0], end=times[-1])
        ],
        position=OrbitPathPoint(
            latitude_deg=here.latitude_deg,
            longitude_deg=here.longitude_deg,
            altitude_km=here.altitude_km,
        ),
        subsolar_latitude_deg=sun.latitude_deg,
        subsolar_longitude_deg=sun.longitude_deg,
    )
