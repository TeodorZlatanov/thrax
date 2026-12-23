"""Which spacecraft each station serves while several want it: one at a time.

The station goes to the spacecraft whose Pass began first, unless the Operator chose the other for
that overlap. Whoever has it keeps it to the end of its Pass.
"""

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from pydantic import AwareDatetime, BaseModel, TypeAdapter, ValidationError

from thrax.made_by import MadeBy

CHOICES_FILE_NAME = "station-choices.jsonl"
IN_VIEW_FILE_NAME = "in-view.json"

SAME_OVERLAP_WITHIN = timedelta(minutes=5)
"""How far a newer element set may move an overlap's start: seconds, so this is generous."""

LONGEST_PASS = timedelta(minutes=30)
"""Longer than any Pass in low orbit, so an older AOS is an earlier Pass's."""

GONE_AFTER = timedelta(minutes=1)
"""A spacecraft no emulator has asked for in this long gives its stations up: its Simulator is
down, or it was retired. A restart of either service takes less."""

logger = logging.getLogger(__name__)

_IN_VIEW = TypeAdapter(dict[str, dict[int, AwareDatetime]])


class Allocation(Protocol):
    """What one spacecraft's emulator asks of the stations it shares."""

    def serves(self, station_id: str, utc: datetime, *, in_view: bool) -> bool:
        """Say whether the spacecraft sees the station at `utc`; return whether it is served."""
        ...


class AlwaysFree:
    """Stations with one spacecraft to serve, as in a Scenario run."""

    def serves(self, station_id: str, utc: datetime, *, in_view: bool) -> bool:
        """Serve the spacecraft whenever it is in view."""
        return in_view


class StationChoice(BaseModel):
    """The Operator's choice for one Station conflict."""

    station_id: str
    between: tuple[int, int]
    """The two spacecraft, by catalogue number."""
    overlap_start: AwareDatetime
    overlap_end: AwareDatetime
    chosen: int
    chosen_at: AwareDatetime
    from_plan: bool = False
    """Whether it came with an approved Pass plan, not one by one by hand."""
    by: MadeBy | None = None
    """Who chose it by hand; a plan keeps who approved it itself."""

    def settles(self, station_id: str, one: int, other: int, at: datetime) -> bool:
        """Whether this is the choice between `one` and `other` at the station at `at`."""
        return (
            self.station_id == station_id
            and set(self.between) == {one, other}
            and self.overlap_start - SAME_OVERLAP_WITHIN
            <= at
            <= self.overlap_end + SAME_OVERLAP_WITHIN
        )


class StationChoices:
    """Every choice (D39), one JSON line each, added to and never rewritten."""

    def __init__(self, folder: Path) -> None:
        """Keep the choices in `folder`, which must exist and be writable."""
        self._file = folder / CHOICES_FILE_NAME
        self._by_hand: list[StationChoice] = []
        # A plan adds about ninety a day and every emulator asks each second, so they are found by
        # station and pair, not by going through them all.
        self._between: dict[tuple[str, frozenset[int]], list[StationChoice]] = {}
        for choice in self._read():
            self._take_in(choice)

    def add(self, *choices: StationChoice) -> None:
        """Keep `choices`, all in one write; a later one for the same overlap takes its place."""
        with self._file.open("a", encoding="utf-8") as kept:
            kept.write("".join(choice.model_dump_json() + "\n" for choice in choices))
        for choice in choices:
            self._take_in(choice)

    def _take_in(self, choice: StationChoice) -> None:
        self._between.setdefault((choice.station_id, frozenset(choice.between)), []).append(choice)
        if not choice.from_plan:
            self._by_hand.append(choice)

    def newest_by_hand(self, limit: int) -> list[StationChoice]:
        """Return the newest `limit` choices the Operator made one by one, newest first."""
        return self._by_hand[-limit:][::-1]

    def settling(self, station_id: str, one: int, other: int, at: datetime) -> StationChoice | None:
        """Return the newest choice between `one` and `other` at the station at `at`, if any."""
        return next(
            (
                choice
                for choice in reversed(self._between.get((station_id, frozenset((one, other))), []))
                if choice.settles(station_id, one, other, at)
            ),
            None,
        )

    def _read(self) -> list[StationChoice]:
        try:
            lines = self._file.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        choices = []
        for number, line in enumerate(lines, start=1):
            try:
                choices.append(StationChoice.model_validate_json(line))
            except ValidationError as error:
                logger.warning("Station choice line %d is unreadable (%s); skipped", number, error)
        return choices


class SharedStations:
    """The stations every spacecraft of the fleet shares."""

    def __init__(self, choices: StationChoices, folder: Path) -> None:
        """Settle overlaps by `choices`, and keep in `folder` who came into view when.

        A restart in the middle of an overlap would otherwise forget whose Pass began first.
        """
        self._choices = choices
        self._file = folder / IN_VIEW_FILE_NAME
        self._in_view = self._read()
        self._last_asked: dict[int, datetime] = {}
        self._held_by: dict[str, int] = {}

    def for_spacecraft(self, norad_id: int) -> Allocation:
        """Return what `norad_id`'s emulator asks."""
        return _Share(norad_id, self)

    def serving(self, station_id: str, utc: datetime) -> int | None:
        """Return the spacecraft the station serves at `utc`, or None when it is free."""
        # A copy: `/contact` reads this from another thread while the emulators change it.
        in_view = dict(self._in_view.get(station_id, {}))
        waiting = sorted(
            (
                (since, norad_id)
                for norad_id, since in in_view.items()
                if utc - since <= LONGEST_PASS and not self._gone(norad_id, utc)
            ),
        )
        served: int | None = None
        for _, norad_id in waiting:
            if served is None:
                served = norad_id
                continue
            choice = self._choices.settling(station_id, served, norad_id, utc)
            if choice is not None:
                served = choice.chosen
        return served

    def see(self, station_id: str, norad_id: int, utc: datetime, *, in_view: bool) -> None:
        """Take in whether the station sees the spacecraft at `utc`."""
        self._last_asked[norad_id] = utc
        seen = self._in_view.setdefault(station_id, {})
        since = seen.get(norad_id)
        if in_view and (since is None or utc - since > LONGEST_PASS):
            seen[norad_id] = utc
        elif not in_view and since is not None:
            del seen[norad_id]
        else:
            return
        self._save()

    def take(self, station_id: str, norad_id: int, utc: datetime) -> bool:
        """Say whether the station is the spacecraft's now, taking it when it is free.

        One that loses the station gives it up the next time it asks, and only then can the other
        take it, so it never serves two.
        """
        holder = self._held_by.get(station_id)
        if self.serving(station_id, utc) != norad_id:
            if holder == norad_id:
                del self._held_by[station_id]
            return False
        if holder not in (None, norad_id) and not self._gone(holder, utc):
            return False
        self._held_by[station_id] = norad_id
        return True

    def _gone(self, norad_id: int, utc: datetime) -> bool:
        return utc - self._last_asked.setdefault(norad_id, utc) > GONE_AFTER

    def _read(self) -> dict[str, dict[int, datetime]]:
        try:
            return _IN_VIEW.validate_json(self._file.read_bytes())
        except FileNotFoundError:
            return {}
        except ValidationError as error:
            logger.warning("%s is unreadable (%s); it starts empty", self._file, error)
            return {}

    def _save(self) -> None:
        partial = self._file.with_suffix(".partial")
        partial.write_text(json.dumps(_IN_VIEW.dump_python(self._in_view, mode="json")))
        partial.replace(self._file)


class _Share:
    def __init__(self, norad_id: int, stations: SharedStations) -> None:
        self._norad_id = norad_id
        self._stations = stations

    def serves(self, station_id: str, utc: datetime, *, in_view: bool) -> bool:
        self._stations.see(station_id, self._norad_id, utc, in_view=in_view)
        return self._stations.take(station_id, self._norad_id, utc)
