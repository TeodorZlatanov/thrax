"""Station conflicts: two spacecraft in one station's view at once, from their predicted Passes."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations

from thrax.flight_dynamics.predictions import StationPass
from thrax.ground_stations.status import window_overlapping


@dataclass(frozen=True)
class SpacecraftPass:
    """One spacecraft's Pass over the contested station."""

    norad_id: int
    station_pass: StationPass

    @property
    def aos(self) -> datetime:
        """When it comes into the station's view."""
        return self.station_pass.found.aos

    @property
    def los(self) -> datetime:
        """When it leaves it."""
        return self.station_pass.found.los


@dataclass(frozen=True)
class StationConflict:
    """Two Passes over one station that overlap, the earlier AOS first."""

    first: SpacecraftPass
    second: SpacecraftPass

    @property
    def station_id(self) -> str:
        """The station both want."""
        return self.first.station_pass.station.id

    @property
    def start(self) -> datetime:
        """When both are in view: the later AOS."""
        return self.second.aos

    @property
    def end(self) -> datetime:
        """When one of them leaves: the earlier LOS."""
        return min(self.first.los, self.second.los)

    @property
    def id(self) -> str:
        """Name it by its two Passes, which a new element set moves by seconds."""
        return (
            f"{self.first.norad_id}-{self.first.station_pass.id}"
            f"-{self.second.norad_id}-{self.second.station_pass.id}"
        )


def _usable(station_pass: StationPass) -> bool:
    """Whether the station can be used at all then: it isn't in maintenance."""
    found = station_pass.found
    return window_overlapping(station_pass.station, found.aos, found.los) is None


def station_conflicts(
    passes: Mapping[int, Sequence[StationPass]], *, after: datetime, until: datetime
) -> list[StationConflict]:
    """Return the overlaps still to end `after` and begun by `until`, soonest first.

    `passes` holds each spacecraft's, by catalogue number. With three in view at once, each pair
    is a conflict of its own.
    """
    wanted = {
        norad_id: [
            SpacecraftPass(norad_id, each)
            for each in found
            if each.found.los > after and each.found.aos <= until and _usable(each)
        ]
        for norad_id, found in passes.items()
    }
    conflicts = []
    for one, other in combinations(sorted(wanted), 2):
        for mine in wanted[one]:
            for theirs in wanted[other]:
                if mine.station_pass.station.id != theirs.station_pass.station.id:
                    continue
                first, second = sorted((mine, theirs), key=lambda each: (each.aos, each.norad_id))
                conflict = StationConflict(first, second)
                if conflict.start < conflict.end and conflict.end > after:
                    conflicts.append(conflict)
    return sorted(conflicts, key=lambda conflict: (conflict.start, conflict.id))


def next_pass_after(passes: Sequence[StationPass], lost: SpacecraftPass) -> StationPass | None:
    """Return the spacecraft's next usable Pass that ends after `lost` does, at any station."""
    later = [
        each
        for each in passes
        if each.id != lost.station_pass.id and each.found.los > lost.los and _usable(each)
    ]
    return min(later, key=lambda each: each.found.aos) if later else None
