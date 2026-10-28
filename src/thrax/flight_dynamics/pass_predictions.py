"""The pass predictions (D4): a week of passes over every station, kept in memory."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.passes import Pass, PassStation, find_passes
from thrax.astro.propagation import Orbit
from thrax.flight_dynamics.stations import GroundStation

PREDICTION_SPAN = timedelta(days=7)
RECOMPUTE_WHEN_LEFT = timedelta(days=6)
# Starting before the Sim Clock gives a pass already in progress its real AOS.
LOOK_BACK = timedelta(minutes=30)

PassFinder = Callable[..., list[list[Pass]]]


@dataclass(frozen=True)
class StationPass:
    """A pass, with the station it is over and the id the pass panel knows it by."""

    id: str
    station: GroundStation
    found: Pass


@dataclass(frozen=True)
class Prediction:
    """Every whole pass between `start` and `end`, soonest AOS first, from one element set."""

    element_set_epoch: datetime
    start: datetime
    end: datetime
    passes: Sequence[StationPass]


def pass_id(station: GroundStation, aos: datetime) -> str:
    """Return the pass's id: its station and AOS, which a new element set moves by seconds."""
    return f"{station.id}-{aos:%Y%m%dT%H%M%SZ}"


class PassPredictions:
    """Keeps the latest prediction, and recomputes it when it no longer serves.

    `update_if_due` blocks for about a second, so the service calls it off the event loop. Readers
    see either the old prediction or the new one, never a half-built one.
    """

    def __init__(self, stations: Sequence[GroundStation], finder: PassFinder = find_passes) -> None:
        """Predict for these stations, with `finder` doing the search (a fake in tests)."""
        self._stations = list(stations)
        self._finder = finder
        self._latest: Prediction | None = None

    @property
    def latest(self) -> Prediction | None:
        """Return the newest finished prediction, or None before the first one finishes."""
        return self._latest

    def update_if_due(self, orbit: Orbit, element_set_epoch: datetime, now: datetime) -> None:
        """Recompute when there is none, the element set changed, or under 6 days are left."""
        latest = self._latest
        if (
            latest is not None
            and latest.element_set_epoch == element_set_epoch
            and latest.end - now >= RECOMPUTE_WHEN_LEFT
        ):
            return
        start, end = now - LOOK_BACK, now + PREDICTION_SPAN
        found = self._finder(
            orbit,
            [
                PassStation(station.position(), station.elevation_mask.degrees)
                for station in self._stations
            ],
            start=start,
            end=end,
        )
        passes = [
            StationPass(id=pass_id(station, each.aos), station=station, found=each)
            for station, station_passes in zip(self._stations, found, strict=True)
            for each in station_passes
            if not (each.cut_at_start or each.cut_at_end)
        ]
        self._latest = Prediction(
            element_set_epoch=element_set_epoch,
            start=start,
            end=end,
            passes=sorted(passes, key=lambda station_pass: station_pass.found.aos),
        )
