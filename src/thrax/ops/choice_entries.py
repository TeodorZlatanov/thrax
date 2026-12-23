"""Station conflicts as the Emulator answers them, and the Logbook's entries of the choices."""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Protocol

import httpx2
from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError

from thrax.made_by import MadeBy
from thrax.ops.fleet_client import KnownFleet
from thrax.ops.logbook import AutomaticEntry, Logbook

logger = logging.getLogger(__name__)


class MadeChoice(BaseModel):
    """One choice as the Ground Station Emulator keeps it."""

    station_id: str
    between: tuple[int, int]
    """The two spacecraft, by catalogue number."""
    overlap_start: AwareDatetime
    chosen: int
    chosen_at: AwareDatetime
    by: MadeBy | None = None


class ConflictingPass(BaseModel):
    """One of the two Passes that want the station at once."""

    spacecraft: int
    pass_id: str
    aos: AwareDatetime
    los: AwareDatetime
    max_elevation_deg: float


class PredictedConflict(BaseModel):
    """A Station conflict of the next 24 hours, the earlier AOS first."""

    id: str
    station_id: str
    overlap_start: AwareDatetime
    overlap_end: AwareDatetime
    passes: tuple[ConflictingPass, ConflictingPass]
    gets_the_station: int
    chosen_at: AwareDatetime | None
    """When the Operator chose it by hand; None when nobody did."""
    settled: bool
    """The overlap has begun, so it can't be changed."""
    from_plan: bool = False
    """Whether the choice came with an approved Pass plan."""

    @property
    def chosen_by_hand_at(self) -> datetime | None:
        """When the Operator gave it to one by hand on S4; None when nobody did."""
        return None if self.from_plan else self.chosen_at


class PlannedChoice(BaseModel):
    """Who an approved Pass plan gives one Station conflict to."""

    conflict_id: str
    spacecraft: int


class TakenChoices(BaseModel):
    """How many of an approved plan's choices the Emulator took, and how many came too late."""

    applied: int
    left: int


_CHOICES = TypeAdapter(list[MadeChoice])
_CONFLICTS = TypeAdapter(list[PredictedConflict])


class ChoicesSource(Protocol):
    """Where conflicts and choices come from: the Ground Station Emulator, or a fake in tests."""

    def conflicts(self) -> list[PredictedConflict] | None:
        """Return the Station conflicts of the next 24 hours; None when they can't be read."""
        ...

    def take_plan(self, choices: list[PlannedChoice]) -> TakenChoices | None:
        """Have the stations follow an approved plan; None when they can't be told."""
        ...

    def newest_choices(self) -> list[MadeChoice] | None:
        """Return the newest choices; None when they can't be read."""
        ...


class ChoicesClient:
    """Reads the Ground Station Emulator's `/conflicts` and `/choices`."""

    def __init__(self, base_url: str, *, timeout_s: float = 2.0) -> None:
        """Read the emulator at `base_url`, such as `http://stations:8003`."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def newest_choices(self) -> list[MadeChoice] | None:
        """Return the newest choices; None when they can't be read."""
        try:
            response = httpx2.get(f"{self._base_url}/choices", timeout=self._timeout_s)
            response.raise_for_status()
            return _CHOICES.validate_json(response.content)
        except (httpx2.HTTPError, ValidationError) as error:
            logger.warning("The emulator's station choices can't be read (%s)", error)
            return None

    def conflicts(self) -> list[PredictedConflict] | None:
        """Return the Station conflicts of the next 24 hours; None when they can't be read."""
        try:
            response = httpx2.get(f"{self._base_url}/conflicts", timeout=self._timeout_s)
            response.raise_for_status()
            return _CONFLICTS.validate_json(response.content)
        except (httpx2.HTTPError, ValidationError) as error:
            logger.warning("The Station conflicts can't be read (%s)", error)
            return None

    def take_plan(self, choices: list[PlannedChoice]) -> TakenChoices | None:
        """Have the stations follow an approved plan; None when they can't be told."""
        try:
            response = httpx2.post(
                f"{self._base_url}/choices/plan",
                json={"choices": [each.model_dump() for each in choices]},
                timeout=self._timeout_s,
            )
            response.raise_for_status()
            return TakenChoices.model_validate_json(response.content)
        except (httpx2.HTTPError, ValidationError) as error:
            logger.warning("The Emulator didn't take the Pass plan (%s)", error)
            return None


class ChoiceWatcher:
    """Writes each choice once, in the Logbook of the spacecraft that got the station."""

    def __init__(
        self, choices: ChoicesSource, fleet: KnownFleet, logbook_of: Callable[[str], Logbook]
    ) -> None:
        """Read `choices` and `fleet`, and write to the Logbook `logbook_of` gives for a mission."""
        self._choices = choices
        self._fleet = fleet
        self._logbook_of = logbook_of

    def check(self) -> None:
        """Write the entry of each choice that has none yet."""
        choices = self._choices.newest_choices()
        if not choices:
            return
        known = {each.norad_id: each for each in self._fleet.refresh()}
        for choice in choices:
            chosen = known.get(choice.chosen)
            other = known.get(next(each for each in choice.between if each != choice.chosen))
            if chosen is None or other is None:
                continue
            self._logbook_of(chosen.mission).add_automatic(
                AutomaticEntry(
                    at=choice.chosen_at,
                    kind="pass",
                    text=f"{choice.station_id.upper()} given to {chosen.name}, not {other.name}, "
                    f"from {choice.overlap_start:%H:%M:%S} UTC",
                    subject_kind="station",
                    subject_id=choice.station_id,
                    source_key=f"choice:{choice.station_id}:{choice.chosen_at.isoformat()}",
                    by=choice.by,
                )
            )
