"""The Logbook's entries of the Operator's choices between two spacecraft at one station."""

import logging
from collections.abc import Callable
from typing import Protocol

import httpx2
from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError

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


_CHOICES = TypeAdapter(list[MadeChoice])


class ChoicesSource(Protocol):
    """Where the choices come from: the Ground Station Emulator, or a fake in tests."""

    def newest_choices(self) -> list[MadeChoice] | None:
        """Return the newest choices; None when they can't be read."""
        ...


class ChoicesClient:
    """Reads the Ground Station Emulator's `/choices`."""

    def __init__(self, base_url: str, *, timeout_s: float = 2.0) -> None:
        """Read the emulator at `base_url`, such as `http://stations:8003`."""
        self._url = f"{base_url.rstrip('/')}/choices"
        self._timeout_s = timeout_s

    def newest_choices(self) -> list[MadeChoice] | None:
        """Return the newest choices; None when they can't be read."""
        try:
            response = httpx2.get(self._url, timeout=self._timeout_s)
            response.raise_for_status()
            return _CHOICES.validate_json(response.content)
        except (httpx2.HTTPError, ValidationError) as error:
            logger.warning("The emulator's station choices can't be read (%s)", error)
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
                )
            )
