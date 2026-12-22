"""Automatic Passes: the ground's routine at each Pass of a spacecraft nobody is flying.

At each Pass the uplink station gives it, a spacecraft whose switch is on gets PING, which feeds
its watchdog, and then DUMP, which brings down what its Onboard store recorded since the last
Dump. An Automatic Pass sends nothing else, and leaves a Pass to the Operator who is using it.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import Enum

from pydantic import BaseModel

from thrax.ops.fleet_client import KnownFleet
from thrax.ops.logbook import AutomaticEntry, Logbook
from thrax.ops.stations_client import FinishedPass, InContact, StationsSource
from thrax.ops.yamcs_client import CommandRecord, Outcome, YamcsSource

WAIT_AFTER_TELEMETRY = timedelta(seconds=60)
"""The start of a Pass is the Operator's, and its lowest elevations have the weakest uplink."""

COMMANDS_LOOK_BACK = timedelta(hours=24)
"""How far back the Commands are read: a Command queued before the AOS goes up when released."""

STORE_HOLDS = timedelta(days=7)
"""The Onboard store's 10,080 one-minute samples: a Dump never asks for older ones."""

NEW_SAMPLE_AFTER = timedelta(seconds=90)
"""The store samples once a minute by the onboard clock; the rest covers the second a span is
cut to. Sooner than this after the newest dumped sample, a Dump would find nothing and be
refused."""


class AutomaticDump(BaseModel):
    """An Automatic Pass's DUMP, and how its verification ended; None while on its way."""

    outcome: Outcome | None


class LastAutomaticPass(BaseModel):
    """A spacecraft's last Automatic Pass: when its PING went up, through which station, and how."""

    at: datetime
    station: str | None
    ping: Outcome | None
    """How PING's verification ended; None while on its way."""
    dump: AutomaticDump | None
    """The DUMP that followed; None when none was sent."""


class SpacecraftAutomaticPass(BaseModel):
    """A flying spacecraft's last Automatic Pass, as S17 shows it under the switch."""

    mission: str
    known: bool
    """False when its Yamcs can't be read, so whether there was one isn't known."""
    last: LastAutomaticPass | None


def last_automatic_pass(records: list[CommandRecord]) -> LastAutomaticPass | None:
    """Return the newest Automatic Pass in `records`, a spacecraft's Commands; None if none."""
    automatic = sorted(
        (record for record in records if record.from_automatic_pass),
        key=lambda record: record.sent_at,
    )
    ping = next((record for record in reversed(automatic) if record.name == "PING"), None)
    if ping is None:
        return None
    dump = next(
        (
            record
            for record in automatic
            if record.name == "DUMP" and record.sent_at >= ping.sent_at
        ),
        None,
    )
    return LastAutomaticPass(
        at=ping.sent_at,
        station=ping.station,
        ping=ping.outcome,
        dump=None if dump is None else AutomaticDump(outcome=dump.outcome),
    )


class Step(Enum):
    """What an Automatic Pass does next in a contact."""

    WAIT = "wait"
    STAY_OUT = "stay out"
    SEND_PING = "send PING"
    SEND_DUMP = "send DUMP"
    DONE = "done"


def _telemetry_waited(telemetry_since: datetime | None, now: datetime) -> bool:
    """Whether the contact's first minute of Telemetry, the Operator's, is over."""
    return telemetry_since is not None and now - telemetry_since >= WAIT_AFTER_TELEMETRY


def _went_up(record: CommandRecord) -> bool:
    """Whether a Command left the ground: released, not held, and not taken out of the queue."""
    return not record.waiting_in_queue and record.outcome != "REMOVED"


def next_step(
    *,
    switch_on: bool,
    contact_start: datetime,
    telemetry_since: datetime | None,
    procedure_active: bool,
    records: list[CommandRecord],
    now: datetime,
) -> Step:
    """Decide an Automatic Pass's next step in a contact that began at `contact_start`.

    `records` are the spacecraft's Commands; an automatic one still held counts as on its way.
    """
    if not switch_on or not _telemetry_waited(telemetry_since, now) or procedure_active:
        return Step.WAIT
    this_contact = [record for record in records if record.sent_at >= contact_start]
    if any(_went_up(record) and not record.from_automatic_pass for record in this_contact):
        return Step.STAY_OUT
    own = [record for record in this_contact if record.from_automatic_pass]
    ping = next((record for record in own if record.name == "PING"), None)
    if ping is None:
        return Step.SEND_PING
    if ping.outcome is None:
        return Step.WAIT
    if ping.outcome != "COMPLETED" or any(record.name == "DUMP" for record in own):
        return Step.DONE
    return Step.SEND_DUMP


def _time_argument(at: datetime) -> str:
    """A time as DUMP's arguments take it, to the whole second: "2026-12-22T08:31:01Z"."""
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def dump_span(newest_dumped: datetime, onboard_now: datetime) -> dict[str, str] | None:
    """Return DUMP's arguments after the newest dumped sample, by the onboard clock.

    None when nothing new can have been recorded since it.
    """
    if onboard_now - newest_dumped < NEW_SAMPLE_AFTER:
        return None
    return {
        "from": _time_argument(newest_dumped + timedelta(seconds=1)),
        "to": _time_argument(onboard_now),
    }


@dataclass(frozen=True)
class _Contact:
    """A contact with an uplink station, however often the uplink station changes in it."""

    start: datetime
    """Its first AOS, through every Pass that overlapped the one before."""
    telemetry_since: datetime | None = None
    """When Telemetry was first seen in it; None until then."""
    held_cleared: bool = False
    """Whether the automation's own Commands left held have been taken out of the queue."""
    finished: bool = False
    """Whether its Automatic Pass is over: done, stayed out of, or with nothing new to Dump."""


def contact_start(links: list[InContact], logged: list[FinishedPass]) -> datetime:
    """Return when the contact `links` are in began, going back through the Passes in `logged`.

    A Pass logged at its LOS overlapped the contact if it ended after the contact's start so
    far; its AOS is then the start. After a restart of `ops`, so a PING through a station that
    has since lost the spacecraft still counts for this contact.
    """
    start = min(link.aos for link in links)
    for finished in sorted(logged, key=lambda each: each.aos, reverse=True):
        if finished.aos < start <= finished.los:
            start = finished.aos
    return start


class AutomaticPassWatcher:
    """Sends one spacecraft's Automatic Pass Commands, one step each check."""

    def __init__(
        self,
        *,
        switch: Callable[[], bool],
        stations: StationsSource,
        yamcs: YamcsSource,
        procedure_active: Callable[[], bool],
        now: Callable[[], datetime],
    ) -> None:
        """Watch the spacecraft's contact in `stations` and send through `yamcs` while `switch`.

        `procedure_active` says whether a Procedure run on the spacecraft is active.
        """
        self._switch = switch
        self._stations = stations
        self._yamcs = yamcs
        self._procedure_active = procedure_active
        self._now = now
        self._contact: _Contact | None = None

    def check(self) -> None:
        """Take the contact's Automatic Pass one step further, if it is time to."""
        now = self._now()
        links = self._stations.in_contact()
        if links is None:
            return
        uplink = next((link for link in links if link.carries_commands), None)
        if uplink is None:
            self._contact = None
            return
        contact = self._contact or _Contact(
            start=contact_start(links, self._stations.finished_passes() or [])
        )
        if contact.telemetry_since is None and any(link.frames_received > 0 for link in links):
            contact = replace(contact, telemetry_since=now)
        self._contact = contact
        if not contact.held_cleared:
            self._contact = replace(contact, held_cleared=self._clear_held(now))
            return
        if contact.finished or not _telemetry_waited(contact.telemetry_since, now):
            return
        records = self._yamcs.commands_since(now - COMMANDS_LOOK_BACK)
        if records is None:
            return
        step = next_step(
            switch_on=self._switch(),
            contact_start=contact.start,
            telemetry_since=contact.telemetry_since,
            procedure_active=self._procedure_active(),
            records=records,
            now=now,
        )
        if step in (Step.DONE, Step.STAY_OUT):
            self._contact = replace(contact, finished=True)
            return
        if step is Step.SEND_PING:
            sent = self._send("PING", {}, uplink)
        elif step is Step.SEND_DUMP:
            newest_dumped = self._yamcs.newest_dumped_in(now - STORE_HOLDS, now)
            if newest_dumped is None:
                return
            span = dump_span(newest_dumped, self._onboard_now(now))
            if span is None:
                self._contact = replace(contact, finished=True)
                return
            sent = self._send("DUMP", span, uplink)
        else:
            return
        if not sent:
            # Yamcs may have taken it and its answer been lost: look for it held next time.
            self._contact = replace(contact, held_cleared=False)

    def _clear_held(self, now: datetime) -> bool:
        """Take the automation's own Commands left held out of the queue; return whether done.

        One is left when Yamcs's answer to it was lost, or `ops` stopped before releasing it.
        """
        records = self._yamcs.commands_since(now - COMMANDS_LOOK_BACK)
        if records is None:
            return False
        return self._yamcs.reject_held(
            [
                record.id
                for record in records
                if record.from_automatic_pass and record.waiting_in_queue
            ]
        )

    def _send(self, name: str, arguments: dict[str, str], uplink: InContact) -> bool:
        """Send one Command through the uplink station; return whether Yamcs took it."""
        return self._yamcs.send_automatic(name, arguments, uplink.station_name) is not None

    def _onboard_now(self, now: datetime) -> datetime:
        """The onboard clock now, by the offset measured from Housekeeping, or the Sim Clock."""
        offset = self._yamcs.onboard_offset()
        return now + timedelta(seconds=offset.seconds if offset else 0.0)


class SwitchWatcher:
    """Writes each turn of a spacecraft's Automatic Passes switch in its Logbook, once."""

    def __init__(self, fleet: KnownFleet, logbook_of: Callable[[str], Logbook]) -> None:
        """Read `fleet`, and write to the Logbook `logbook_of` gives for a mission."""
        self._fleet = fleet
        self._logbook_of = logbook_of
        self._written: set[str] = set()

    def check(self) -> None:
        """Write the entry of each spacecraft's last turn that has none yet."""
        for spacecraft in self._fleet.refresh():
            turned_at = spacecraft.automatic_passes_turned_at
            if turned_at is None:
                continue
            source_key = f"automatic-passes:{spacecraft.norad_id}:{turned_at.isoformat()}"
            if source_key in self._written:
                continue
            self._logbook_of(spacecraft.mission).add_automatic(
                AutomaticEntry(
                    at=turned_at,
                    kind="pass",
                    text=f"Automatic Passes {'on' if spacecraft.automatic_passes else 'off'}",
                    subject_kind="spacecraft",
                    subject_id=str(spacecraft.norad_id),
                    source_key=source_key,
                )
            )
            self._written.add(source_key)
