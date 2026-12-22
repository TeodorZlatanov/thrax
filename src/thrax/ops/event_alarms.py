"""Alarms for what Yamcs can't see itself, raised by posting ops events to Yamcs.

A WARNING or CRITICAL event raises an alarm named by the event's type; an INFO event of the same
type puts it back to normal, so acknowledging it ends it.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from thrax.ops.flight_dynamics_client import FlightDynamicsSource
from thrax.ops.stations_client import StationsSource
from thrax.ops.yamcs_client import (
    OPS_EVENTS,
    AlarmLevel,
    EventSeverity,
    YamcsSource,
)

OFFLINE_AFTER = timedelta(minutes=1)
"""How long the Ground Station Emulator may go unanswered before its stations count as Offline:
longer than a restart of the service takes."""

COMMANDS_LOOK_BACK = timedelta(hours=24)
"""How far back failed Commands are looked for, as the Logbook's Command entries are."""

STATIONS_OFFLINE = "stations-offline"
ELEMENT_SET_STALE = "element-set-stale"

_SEVERITY: dict[AlarmLevel, EventSeverity] = {"WARN": "WARNING", "ALARM": "CRITICAL"}


def command_failed_type(command_id: str) -> str:
    """The event type of one failed Command: one alarm each, so each is acknowledged."""
    return f"command-failed-{command_id}"


class EventWatcher:
    """Posts the ops events: stations Offline, the element set stale, and each failed Command.

    Each check reads the event alarms Yamcs still holds before posting, so an event is posted
    only when its state changes, across restarts of either service.
    """

    def __init__(
        self,
        stations: StationsSource,
        flight_dynamics: FlightDynamicsSource,
        yamcs: YamcsSource,
        now: Callable[[], datetime],
    ) -> None:
        """Watch `stations`, `flight_dynamics` and `yamcs`'s command history; post to `yamcs`."""
        self._stations = stations
        self._flight_dynamics = flight_dynamics
        self._yamcs = yamcs
        self._now = now
        self._unanswered_since: datetime | None = None

    def _raise(self, event_type: str, level: AlarmLevel, message: str) -> None:
        raised = self._yamcs.raised_event_alarms()
        if raised is not None and raised.get(event_type) != level:
            self._yamcs.post_event(_SEVERITY[level], event_type, message)

    def _back_to_normal(self, event_type: str, message: str) -> None:
        raised = self._yamcs.raised_event_alarms()
        if raised is not None and event_type in raised:
            self._yamcs.post_event("INFO", event_type, message)

    def check_stations(self) -> None:
        """Raise an ALARM once the emulator has gone a minute unanswered; end it when it answers."""
        now = self._now()
        if self._stations.in_contact() is None:
            self._unanswered_since = self._unanswered_since or now
            if now - self._unanswered_since >= OFFLINE_AFTER:
                self._raise(
                    STATIONS_OFFLINE,
                    "ALARM",
                    "Ground stations Offline: the Ground Station Emulator isn't responding",
                )
            return
        self._unanswered_since = None
        self._back_to_normal(
            STATIONS_OFFLINE, "Ground stations back: the Ground Station Emulator answers again"
        )

    def check_element_set(self) -> None:
        """Raise a WARN past 3 days and an ALARM past 7, as Flight Dynamics judges the age."""
        age = self._flight_dynamics.element_set_age()
        if age is None:
            return
        days = f"{age.age_hours / 24:.1f} days old"
        match age.staleness:
            case "warning":
                self._raise(ELEMENT_SET_STALE, "WARN", f"Element set stale: {days}")
            case "alarm":
                self._raise(ELEMENT_SET_STALE, "ALARM", f"Element set stale: {days}")
            case "nominal":
                self._back_to_normal(ELEMENT_SET_STALE, f"Element set fresh: {days}")

    def check_commands(self) -> None:
        """Raise a WARN for each Command that failed or timed out, once, back to normal at once.

        The failure is over by the time it is seen, so only its acknowledgement is left to do. An
        Automatic Pass's is left out: its spacecraft's own alarms say if it is in trouble.
        """
        since = self._now() - COMMANDS_LOOK_BACK
        failed = [
            record
            for record in self._yamcs.commands_since(since) or []
            if record.outcome in ("FAILED", "TIMED OUT") and not record.from_automatic_pass
        ]
        if not failed:
            return
        archived = self._yamcs.alarms_since(since)
        if archived is None:
            return
        posted = {alarm.name for alarm in archived}
        for record in failed:
            event_type = command_failed_type(record.id)
            if f"{OPS_EVENTS}/{event_type}" in posted:
                continue
            command = " ".join([record.name, *record.arguments])
            message = f"Command failed: {command} · {record.outcome}"
            if self._yamcs.post_event("WARNING", event_type, message):
                self._yamcs.post_event("INFO", event_type, message)
