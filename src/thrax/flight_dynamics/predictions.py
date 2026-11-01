"""The predictions (D4, D26): passes over every station, eclipses, and Imaging Opportunities.

Passes and eclipses run from a day back to a week ahead, Imaging Opportunities from now.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.eclipse import Eclipse, find_eclipses
from thrax.astro.frames import WGS84_EQUATORIAL_RADIUS_KM, teme_to_earth_fixed
from thrax.astro.look_angles import earth_fixed_position, look_angles
from thrax.astro.off_nadir import elevation_at_off_nadir_deg, off_nadir_deg
from thrax.astro.passes import Pass, PassStation, find_passes
from thrax.astro.propagation import Orbit
from thrax.astro.sun import sun_position
from thrax.flight_dynamics.targets import AreaOfInterest
from thrax.ground_stations.catalogue import GroundStation

PREDICTION_SPAN = timedelta(days=7)
RECOMPUTE_WHEN_LEFT = timedelta(days=6)
# The day before the Sim Clock holds the eclipse bands of the Telemetry plot. The extra hour gives
# an eclipse (about 35 minutes long) already under way at either edge of that day its real entry,
# and a pass already in progress its real AOS.
LOOK_BACK = timedelta(hours=25)

SUNLIT_ABOVE_DEG = 10.0
"""The Sun must be this high over an Area of Interest for an Image of it to be any use."""

PassFinder = Callable[..., list[list[Pass]]]
EclipseFinder = Callable[..., list[Eclipse]]


@dataclass(frozen=True)
class StationPass:
    """A pass, with the station it is over and the id the pass panel knows it by."""

    id: str
    station: GroundStation
    found: Pass


@dataclass(frozen=True)
class ImagingOpportunity:
    """A window in which an Area of Interest is within the off-nadir limit and sunlit.

    The best moment is the window's least off-nadir angle, its highest elevation.
    """

    id: str
    area: AreaOfInterest
    start: datetime
    end: datetime
    best_at: datetime
    off_nadir_deg: float
    sun_elevation_deg: float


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
    opportunities: Sequence[ImagingOpportunity] = ()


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


def opportunity(area: AreaOfInterest, window: Pass, orbit: Orbit) -> ImagingOpportunity | None:
    """Return `window` over `area` as an Imaging Opportunity; None when the Sun is too low."""
    best = window.max_elevation_utc
    place = area.position()
    sun = look_angles(place, teme_to_earth_fixed(sun_position(best), best)).elevation_deg
    if sun < SUNLIT_ABOVE_DEG:
        return None
    spacecraft = teme_to_earth_fixed(orbit.state_at(best).position_km, best)
    return ImagingOpportunity(
        id=f"{area.id}-{best:%Y%m%dT%H%M%SZ}",
        area=area,
        start=window.aos,
        end=window.los,
        best_at=best,
        off_nadir_deg=off_nadir_deg(spacecraft, earth_fixed_position(place)),
        sun_elevation_deg=sun,
    )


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
        areas: Sequence[AreaOfInterest] = (),
        off_nadir_limit_deg: float = 30.0,
        pass_finder: PassFinder = find_passes,
        eclipse_finder: EclipseFinder = find_eclipses,
    ) -> None:
        """Predict for these stations and Areas of Interest; tests hand in fake finders."""
        self._stations = list(stations)
        self._areas = list(areas)
        self._off_nadir_limit_deg = off_nadir_limit_deg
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
        # An Area of Interest is a station whose mask is the elevation of the off-nadir limit.
        # The altitude is now's: over a week it changes by a few km, the mask by under 0.2°.
        altitude = orbit.state_at(now).position_km.magnitude() - WGS84_EQUATORIAL_RADIUS_KM
        limit = elevation_at_off_nadir_deg(
            off_nadir_deg=self._off_nadir_limit_deg, altitude_km=altitude
        )
        found = self._pass_finder(
            orbit,
            [
                *(
                    PassStation(station.position(), station.elevation_mask.degrees)
                    for station in self._stations
                ),
                *(PassStation(area.position(), limit) for area in self._areas),
            ],
            start=start,
            end=end,
        )
        station_found, area_found = found[: len(self._stations)], found[len(self._stations) :]
        opportunities = [
            each
            for area, windows in zip(self._areas, area_found, strict=True)
            for window in windows
            if window.aos >= now
            and not window.cut_at_end
            and (each := opportunity(area, window, orbit)) is not None
        ]
        passes = [
            StationPass(id=pass_id(station, each.aos), station=station, found=each)
            for station, station_passes in zip(self._stations, station_found, strict=True)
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
            opportunities=sorted(opportunities, key=lambda each: each.best_at),
        )
