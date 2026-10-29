"""The Station status rule: whether a station can be used at a time, from its maintenance windows.

Flight Dynamics and the Ground Station Emulator both decide through it, so they never disagree.
Offline isn't decided here: only a caller that can't reach the emulator knows it.
"""

from dataclasses import dataclass
from datetime import datetime

from thrax.ground_stations.catalogue import GroundStation, MaintenanceWindow


@dataclass(frozen=True)
class Online:
    """The station can be used."""


@dataclass(frozen=True)
class InMaintenance:
    """A maintenance window is running: the station hears nothing until it ends."""

    window: MaintenanceWindow


type StationStatus = Online | InMaintenance


def station_status(station: GroundStation, utc: datetime) -> StationStatus:
    """Return the station's status at `utc`; a window runs from its start up to, not at, its end."""
    for window in station.maintenance_windows:
        if window.start <= utc < window.end:
            return InMaintenance(window)
    return Online()


def window_overlapping(
    station: GroundStation, start: datetime, end: datetime
) -> MaintenanceWindow | None:
    """Return the earliest window running at any time from `start` up to `end`, or None.

    A span that ends as a window starts, or starts as one ends, doesn't overlap it.
    """
    in_order = sorted(station.maintenance_windows, key=lambda window: window.start)
    return next((window for window in in_order if window.start < end and start < window.end), None)
