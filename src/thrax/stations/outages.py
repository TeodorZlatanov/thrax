"""Ground station outages: a Scenario run's Fault that puts one station Offline for some hours.

Only the Scenario's Ground Station Emulator takes them, through the endpoints `ops` alone calls.
A station in an outage hears nothing and sends nothing until the outage ends at its set time, or
the Instructor clears it.
"""

from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field


class StationOutage(BaseModel):
    """One station Offline for `hours` from its onset."""

    kind: Literal["station_outage"] = "station_outage"
    station: str
    hours: Annotated[float, Field(gt=0, le=48)] = 6


class ScheduledOutage(BaseModel):
    """An outage of a run: its id from `ops`, its settings, its onset and when it was cleared."""

    id: int
    fault: StationOutage
    onset: AwareDatetime
    cleared_at: AwareDatetime | None = None

    def end(self) -> datetime:
        """When the station comes back: at its set time, or when it was cleared if sooner."""
        planned = self.onset + timedelta(hours=self.fault.hours)
        return planned if self.cleared_at is None else min(planned, self.cleared_at)


class Outages:
    """A run's outages, by id."""

    def __init__(self) -> None:
        """Start with none."""
        self._outages: dict[int, ScheduledOutage] = {}

    def schedule(self, outages: list[ScheduledOutage]) -> None:
        """Replace the schedule."""
        self._outages = {each.id: each for each in outages}

    def add(self, outage: ScheduledOutage) -> None:
        """Add one outage, such as an injected one."""
        self._outages[outage.id] = outage

    def clear(self, outage_id: int, at: datetime) -> ScheduledOutage:
        """Bring the station back at `at`; raises KeyError for an outage the run doesn't have."""
        cleared = self._outages[outage_id].model_copy(update={"cleared_at": at})
        self._outages[outage_id] = cleared
        return cleared

    def listed(self) -> list[ScheduledOutage]:
        """Return every outage, by onset."""
        return sorted(self._outages.values(), key=lambda each: (each.onset, each.id))

    def offline_until(self, station_id: str, at: datetime) -> datetime | None:
        """Return when station `station_id` comes back, if it is in an outage at `at`."""
        ends = [
            each.end()
            for each in self._outages.values()
            if each.fault.station == station_id and each.onset <= at < each.end()
        ]
        return max(ends) if ends else None
