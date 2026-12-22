"""The Pass plan: who gets each station while several spacecraft want it, over the next 24 hours.

Each Pass in a Station conflict gets points, and the one with more gets the station. The points
are few and whole enough to add up on paper. Working a plan out changes nothing: the stations go
on as before.
"""

import itertools
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field

from thrax.fleet.registry import Priority

PLAN_SPAN = timedelta(hours=24)

PRIORITY_POINTS: dict[Priority, int] = {"LOW": 0, "NORMAL": 20, "HIGH": 40}
"""Every weight here is a Thrax assumption. Priority weighs most: at equal priority, choosing the
better Pass hardly changes anyone's contact."""

COMMANDS_POINTS = 15
DOWNLINKS_POINTS = 10

GAP_COUNTS_AFTER = timedelta(hours=6)
GAP_POINTS_PER_HOUR = 5
GAP_POINTS_AT_MOST = 30
"""A safeguard, since contact is rarely more than 5 hours apart. Full, it lifts a spacecraft of
Normal priority over one of High."""
WATCHDOG_SOON = timedelta(hours=12)

ELEVATION_POINTS = 10
DURATION_POINTS = 5
FULL_DURATION = timedelta(minutes=10)

SHORTEST_CONTACT = timedelta(minutes=1)
"""Less than this at a station does nothing for a spacecraft, so it isn't counted as a Pass."""


class PlannedPass(BaseModel):
    """One predicted Pass."""

    model_config = ConfigDict(frozen=True)

    spacecraft: int
    pass_id: str
    station_id: str
    aos: datetime
    los: datetime
    max_elevation_deg: float


@dataclass(frozen=True)
class WantedStation:
    """A Station conflict to decide: two overlapping Passes, the earlier AOS first."""

    id: str
    first: PlannedPass
    second: PlannedPass
    chosen: int | None
    """The spacecraft the Operator gave it to by hand, if they did."""
    begun: bool
    """The overlap has begun, so it can't be changed."""
    stands: int
    """The spacecraft the station goes to as things are, before this plan is approved."""

    @property
    def overlap_start(self) -> datetime:
        """When both are in view."""
        return self.second.aos

    @property
    def overlap_end(self) -> datetime:
        """When one of them leaves."""
        return min(self.first.los, self.second.los)


@dataclass(frozen=True)
class StationAbility:
    """What a station can do for a spacecraft, beyond hearing it."""

    can_transmit: bool
    has_sband: bool


class Need(BaseModel):
    """What one spacecraft's Passes are weighed by; None is not known, and counts nothing."""

    priority: Priority
    commands_wait: bool | None
    downlinks_wait: bool | None
    last_contact: datetime | None
    watchdog_runs_out_at: datetime | None


class PassPoints(BaseModel):
    """One Pass's points, part by part."""

    priority: int
    waiting: int
    without_contact: float
    quality: float

    @computed_field
    @property
    def total(self) -> float:
        """The sum of the parts as they are shown, so it can be checked by adding them."""
        return round(self.priority + self.waiting + self.without_contact + self.quality, 1)


class WeighedPass(BaseModel):
    """A Pass in a conflict, with its points."""

    spacecraft: int
    pass_id: str
    aos: datetime
    los: datetime
    max_elevation_deg: float
    points: PassPoints


class PlannedConflict(BaseModel):
    """A Station conflict, and who the plan gives the station to."""

    id: str
    station_id: str
    overlap_start: datetime
    overlap_end: datetime
    passes: tuple[WeighedPass, WeighedPass]
    gets_the_station: int
    decided_by: Literal["points", "hand", "begun"]
    stands: int
    """The spacecraft that gets the station if this plan isn't approved."""


class Span(BaseModel):
    """A stretch of time."""

    start: datetime
    end: datetime


class ServedPass(BaseModel):
    """A Pass, and the parts of it in which the station serves its spacecraft."""

    spacecraft: int
    pass_id: str
    station_id: str
    aos: datetime
    los: datetime
    served: list[Span]


class Contact(BaseModel):
    """How much contact a spacecraft gets over the plan's 24 hours."""

    passes: int
    minutes: int
    longest_gap_h: float


class PlannedSpacecraft(BaseModel):
    """One spacecraft's contact, by first to arrive and by the plan."""

    spacecraft: int
    priority: Priority
    waiting_known: bool
    """False when what waits on it, or when it was last heard, can't be read."""
    first_to_arrive: Contact
    planned: Contact


class PassPlanComputing(BaseModel):
    """No plan yet: a plan without some spacecraft's Passes would show them as never heard."""

    kind: Literal["computing"] = "computing"
    waiting_for: list[int]
    """The spacecraft whose Passes aren't predicted yet, or can't be read."""


class PassPlan(BaseModel):
    """A proposed plan."""

    kind: Literal["plan"] = "plan"
    at: datetime
    until: datetime
    conflicts: list[PlannedConflict]
    passes: list[ServedPass]
    spacecraft: list[PlannedSpacecraft]


type _Key = tuple[int, str]
type _Winner = Callable[[PlannedPass, PlannedPass], PlannedPass]


def _key(each: PlannedPass) -> _Key:
    return each.spacecraft, each.pass_id


def _first(first: PlannedPass, _second: PlannedPass) -> PlannedPass:
    return first


def served_spans(passes: Sequence[PlannedPass], winner: _Winner) -> dict[_Key, list[Span]]:
    """Return when each Pass at one station is served, with `winner` settling each pair.

    The Ground Station Emulator's rule: of those in view, the one whose Pass began first has the
    station, until one that began later wins it from whoever has it.
    """
    in_order = sorted(passes, key=lambda each: (each.aos, each.spacecraft))
    spans: dict[_Key, list[Span]] = {_key(each): [] for each in in_order}
    edges = sorted({edge for each in in_order for edge in (each.aos, each.los)})
    for start, end in itertools.pairwise(edges):
        served: PlannedPass | None = None
        for each in in_order:
            if each.aos <= start and each.los >= end:
                served = each if served is None else winner(served, each)
        if served is None:
            continue
        mine = spans[_key(served)]
        if mine and mine[-1].end == start:
            mine[-1] = Span(start=mine[-1].start, end=end)
        else:
            mine.append(Span(start=start, end=end))
    return spans


def _length(spans: Sequence[Span]) -> timedelta:
    return sum((span.end - span.start for span in spans), timedelta())


class _Planner:
    """Decides the conflicts soonest first, each knowing the contact the earlier ones gave."""

    def __init__(
        self,
        passes: Sequence[PlannedPass],
        needs: Mapping[int, Need],
        stations: Mapping[str, StationAbility],
    ) -> None:
        self._passes = passes
        self._needs = needs
        self._stations = stations
        self._decided: dict[frozenset[_Key], PlannedPass] = {}
        self._points: dict[_Key, PassPoints] = {}
        self._at_station: dict[str, list[PlannedPass]] = {}
        for each in passes:
            self._at_station.setdefault(each.station_id, []).append(each)
        self._spans: dict[str, dict[_Key, list[Span]]] = {}

    def spans(self, station_id: str) -> dict[_Key, list[Span]]:
        """Return when each Pass at the station is served, as decided so far."""
        if station_id not in self._spans:
            self._spans[station_id] = served_spans(self._at_station[station_id], self._winner)
        return self._spans[station_id]

    def _winner(self, first: PlannedPass, second: PlannedPass) -> PlannedPass:
        return self._decided.get(frozenset((_key(first), _key(second))), first)

    def decide(self, wanted: WantedStation) -> PlannedConflict:
        """Give the station to one of the two."""
        points = (self._points_of(wanted.first), self._points_of(wanted.second))
        chosen = wanted.chosen
        if wanted.begun:
            decided_by = "begun"
            winner = wanted.second if chosen == wanted.second.spacecraft else wanted.first
        elif chosen is not None:
            decided_by = "hand"
            winner = wanted.second if chosen == wanted.second.spacecraft else wanted.first
        else:
            decided_by = "points"
            winner = wanted.second if points[1].total > points[0].total else wanted.first
        self._decided[frozenset((_key(wanted.first), _key(wanted.second)))] = winner
        self._spans.pop(wanted.first.station_id, None)
        first, second = (
            WeighedPass(
                spacecraft=each.spacecraft,
                pass_id=each.pass_id,
                aos=each.aos,
                los=each.los,
                max_elevation_deg=each.max_elevation_deg,
                points=its_points,
            )
            for each, its_points in zip((wanted.first, wanted.second), points, strict=True)
        )
        return PlannedConflict(
            id=wanted.id,
            station_id=wanted.first.station_id,
            overlap_start=wanted.overlap_start,
            overlap_end=wanted.overlap_end,
            passes=(first, second),
            gets_the_station=winner.spacecraft,
            decided_by=decided_by,
            stands=wanted.stands,
        )

    def _points_of(self, each: PlannedPass) -> PassPoints:
        """Return the Pass's points, which it keeps from its first conflict on.

        One order of points settles three or more in view at once without contradiction.
        """
        if _key(each) not in self._points:
            self._points[_key(each)] = self._weighed(each)
        return self._points[_key(each)]

    def _weighed(self, each: PlannedPass) -> PassPoints:
        need = self._needs[each.spacecraft]
        station = self._stations[each.station_id]
        # Every conflict of a Pass over by this AOS came earlier, so its contact is settled.
        contacts = [
            (earlier, self.spans(earlier.station_id)[_key(earlier)])
            for earlier in self._passes
            if earlier.spacecraft == each.spacecraft and earlier.los <= each.aos
        ]
        contacts = [
            (earlier, spans) for earlier, spans in contacts if _length(spans) >= SHORTEST_CONTACT
        ]
        commanded = any(self._stations[earlier.station_id].can_transmit for earlier, _ in contacts)
        downlinked = any(self._stations[earlier.station_id].has_sband for earlier, _ in contacts)
        waiting = 0
        if need.commands_wait and station.can_transmit and not commanded:
            waiting += COMMANDS_POINTS
        if need.downlinks_wait and station.has_sband and not downlinked:
            waiting += DOWNLINKS_POINTS

        heard = [spans[-1].end for _, spans in contacts]
        if need.last_contact is not None:
            heard.append(need.last_contact)
        without_contact = 0.0
        if heard:
            over = (each.aos - max(heard) - GAP_COUNTS_AFTER) / timedelta(hours=1)
            without_contact = min(max(over, 0) * GAP_POINTS_PER_HOUR, GAP_POINTS_AT_MOST)
        runs_out_at = need.watchdog_runs_out_at
        if (
            runs_out_at is not None
            and runs_out_at - each.aos < WATCHDOG_SOON
            and station.can_transmit
            and not commanded
        ):
            without_contact = GAP_POINTS_AT_MOST

        duration = min((each.los - each.aos) / FULL_DURATION, 1)
        quality = ELEVATION_POINTS * each.max_elevation_deg / 90 + DURATION_POINTS * duration
        return PassPoints(
            priority=PRIORITY_POINTS[need.priority],
            waiting=waiting,
            without_contact=round(without_contact, 1),
            quality=round(quality, 1),
        )


def _contact(spans: Sequence[Sequence[Span]], now: datetime, until: datetime) -> Contact:
    """Sum up one spacecraft's contact, given each of its Passes' served spans.

    Two stations hearing it at once count once.
    """
    counted = [each for each in spans if _length(each) >= SHORTEST_CONTACT]
    in_contact = timedelta()
    longest_gap = timedelta()
    heard_until = now
    for span in sorted((span for each in counted for span in each), key=lambda span: span.start):
        start, end = max(span.start, now), min(span.end, until)
        longest_gap = max(longest_gap, start - heard_until)
        if end > heard_until:
            in_contact += end - max(start, heard_until)
            heard_until = end
    longest_gap = max(longest_gap, until - heard_until)
    return Contact(
        passes=len(counted),
        minutes=round(in_contact / timedelta(minutes=1)),
        longest_gap_h=round(longest_gap / timedelta(hours=1), 1),
    )


def propose(
    *,
    now: datetime,
    passes: Sequence[PlannedPass],
    wanted: Sequence[WantedStation],
    needs: Mapping[int, Need],
    stations: Mapping[str, StationAbility],
) -> PassPlan:
    """Work out a plan for the 24 hours from `now`.

    `passes` holds every usable Pass, those in `wanted` included, and `needs` every spacecraft
    that has one.
    """
    until = now + PLAN_SPAN
    planner = _Planner(passes, needs, stations)
    conflicts = [
        planner.decide(each)
        for each in sorted(wanted, key=lambda each: (each.overlap_start, each.id))
    ]

    arriving: dict[_Key, list[Span]] = {}
    planned: dict[_Key, list[Span]] = {}
    for station_id in {each.station_id for each in passes}:
        at_station = [each for each in passes if each.station_id == station_id]
        arriving |= served_spans(at_station, _first)
        planned |= planner.spans(station_id)

    def contact_of(spacecraft: int, spans: Mapping[_Key, list[Span]]) -> Contact:
        return _contact([found for key, found in spans.items() if key[0] == spacecraft], now, until)

    return PassPlan(
        at=now,
        until=until,
        conflicts=conflicts,
        passes=[
            ServedPass(**each.model_dump(exclude={"max_elevation_deg"}), served=planned[_key(each)])
            for each in sorted(passes, key=lambda each: (each.aos, each.spacecraft))
        ],
        spacecraft=[
            PlannedSpacecraft(
                spacecraft=spacecraft,
                priority=need.priority,
                waiting_known=None
                not in (need.commands_wait, need.downlinks_wait, need.last_contact),
                first_to_arrive=contact_of(spacecraft, arriving),
                planned=contact_of(spacecraft, planned),
            )
            for spacecraft, need in needs.items()
        ],
    )
