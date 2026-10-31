"""The predictions (D4): passes over every station and eclipses, a day back and a week ahead."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.eclipse import Eclipse, find_eclipses
from thrax.astro.passes import Pass, PassStation, find_passes
from thrax.astro.propagation import Orbit
from thrax.ground_stations.catalogue import GroundStation

PREDICTION_SPAN = timedelta(days=7)
RECOMPUTE_WHEN_LEFT = timedelta(days=6)
# The day before the Sim Clock holds the eclipse bands of the Telemetry plot. The extra hour gives
# an eclipse (about 35 minutes long) already under way at either edge of that day its real entry,
# and a pass already in progress its real AOS.
LOOK_BACK = timedelta(hours=25)

PassFinder = Callable[..., list[list[Pass]]]
EclipseFinder = Callable[..., list[Eclipse]]


@dataclass(frozen=True)
class StationPass:
    """A pass, with the station it is over and the id the pass panel knows it by."""

    id: str
    station: GroundStation
    found: Pass


@dataclass(frozen=True)
class Prediction:
    """Every whole pass and eclipse between `start` and `end`, soonest first, from one element set.

    Passes and eclipses cut by the window's edges are left out.
    """

    element_set_epoch: datetime
    start: datetime
    end: datetime
    passes: Sequence[StationPass]
    eclipses: Sequence[Eclipse]


@dataclass(frozen=True)
class IlluminationChange:
    """An eclipse entry (`sunlit` False) or exit (`sunlit` True) during a pass."""

    utc: datetime
    sunlit: bool


def illumination_over(
    start: datetime, end: datetime, eclipses: Sequence[Eclipse]
) -> tuple[bool, list[IlluminationChange]]:
    """Return whether the spacecraft is sunlit at `start`, and each change up to `end`."""
    sunlit_at_start = not any(each.entry <= start < each.exit for each in eclipses)
    changes = [
        IlluminationChange(when, sunlit)
        for each in eclipses
        for when, sunlit in ((each.entry, False), (each.exit, True))
        if start < when < end
    ]
    return sunlit_at_start, sorted(changes, key=lambda change: change.utc)


def pass_id(station: GroundStation, aos: datetime) -> str:
    """Return the pass's id: its station and AOS, which a new element set moves by seconds."""
    return f"{station.id}-{aos:%Y%m%dT%H%M%SZ}"


class Predictions:
    """Keeps the latest prediction, and recomputes it when it no longer serves.

    `update_if_due` blocks for about a second, so the service calls it off the event loop. Readers
    see either the old prediction or the new one, never a half-built one.
    """

    def __init__(
        self,
        stations: Sequence[GroundStation],
        *,
        pass_finder: PassFinder = find_passes,
        eclipse_finder: EclipseFinder = find_eclipses,
    ) -> None:
        """Predict for these stations, with the finders doing the searches (fakes in tests)."""
        self._stations = list(stations)
        self._pass_finder = pass_finder
        self._eclipse_finder = eclipse_finder
        self._latest: Prediction | None = None

    @property
    def latest(self) -> Prediction | None:
        """Return the newest finished prediction, or None before the first one finishes."""
        return self._latest

    def forget(self) -> None:
        """Drop the prediction, so the next update recomputes it whatever its epoch and span."""
        self._latest = None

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
        found = self._pass_finder(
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
            eclipses=[
                eclipse
                for eclipse in self._eclipse_finder(orbit, start=start, end=end)
                if not (eclipse.cut_at_start or eclipse.cut_at_end)
            ],
        )
