"""Stand-ins for what the ops service watches, set up by each test."""

from collections.abc import Callable
from datetime import UTC, datetime

from thrax.ops.flight_dynamics_client import ElementSetAge
from thrax.ops.stations_client import FinishedPass, InContact
from thrax.ops.yamcs_client import (
    OPS_EVENTS,
    AlarmLevel,
    AlarmRecord,
    CommandRecord,
    EventSeverity,
    ReceivedValue,
    ValueRange,
)


class FakeStations:
    """A Ground Station Emulator whose contact and pass log a test sets; None is unreachable."""

    def __init__(self) -> None:
        self.contact: list[InContact] | None = []
        self.passes: list[FinishedPass] | None = []

    def in_contact(self) -> list[InContact] | None:
        return self.contact

    def finished_passes(self) -> list[FinishedPass] | None:
        return self.passes


class NoStations(FakeStations):
    """An emulator with nobody in contact and nothing logged."""


class FakeFlightDynamics:
    """Flight Dynamics with the element set age a test sets; None is no element set."""

    def __init__(self) -> None:
        self.age: ElementSetAge | None = ElementSetAge(age_hours=20.0, staleness="nominal")

    def element_set_age(self) -> ElementSetAge | None:
        return self.age


class FakeYamcs:
    """A Yamcs whose command history, values and alarms a test sets; None is unreachable.

    Posted events act as Yamcs's event alarm server does: WARNING or CRITICAL raises an alarm, or
    raises its level, and archives it; INFO puts it back to normal.
    """

    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.now = now
        self.events: list[tuple[EventSeverity, str, str]] = []
        self.raised: dict[str, AlarmLevel] | None = {}
        self.accepts_events = True
        self.commands: list[CommandRecord] | None = []
        self.held: set[str] | None = set()
        self.ranges: dict[str, list[ValueRange]] | None = {}
        self.alarms: list[AlarmRecord] | None = []
        self.received: dict[str, ReceivedValue] = {}

    def commands_since(self, start: datetime) -> list[CommandRecord] | None:
        if self.commands is None:
            return None
        return [command for command in self.commands if command.sent_at >= start]

    def held_command_ids(self) -> set[str] | None:
        return self.held

    def value_ranges(self, parameter: str, start: datetime) -> list[ValueRange] | None:
        if self.ranges is None:
            return None
        return [each for each in self.ranges.get(parameter, []) if each.start >= start]

    def alarms_since(self, start: datetime) -> list[AlarmRecord] | None:
        if self.alarms is None:
            return None
        return [alarm for alarm in self.alarms if alarm.triggered_at >= start]

    def received_value(self, parameter: str) -> ReceivedValue | None:
        return self.received.get(parameter)

    def raised_event_alarms(self) -> dict[str, AlarmLevel] | None:
        return None if self.raised is None else dict(self.raised)

    def post_event(self, severity: EventSeverity, event_type: str, message: str) -> bool:
        if not self.accepts_events or self.raised is None:
            return False
        self.events.append((severity, event_type, message))
        if severity == "INFO":
            self.raised.pop(event_type, None)
            return True
        level: AlarmLevel = "WARN" if severity == "WARNING" else "ALARM"
        if event_type not in self.raised and self.alarms is not None:
            self.alarms.append(
                AlarmRecord(
                    name=f"{OPS_EVENTS}/{event_type}",
                    seq_num=len(self.events),
                    level=level,
                    triggered_at=self.now(),
                    label=message,
                    value=None,
                    dumped=False,
                    acknowledged_at=None,
                    comment=None,
                )
            )
        self.raised[event_type] = level
        return True
