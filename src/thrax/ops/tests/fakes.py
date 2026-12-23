"""Stand-ins for what the ops service watches, set up by each test."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

from thrax.made_by import MadeBy
from thrax.ops.cloud_cover import Place
from thrax.ops.earth_search import ClearScenes, Scene
from thrax.ops.flight_dynamics_client import (
    AreaOfInterest,
    ElementSetAge,
    ElementSetInUse,
    ImagingOpportunity,
    PredictedPass,
)
from thrax.ops.scenario_services import ScenarioServiceError, SimulatorClock
from thrax.ops.sentinel_view import ImageFootprint, SentinelView
from thrax.ops.stations_client import FinishedPass, InContact
from thrax.ops.yamcs_client import (
    OPS_EVENTS,
    ActiveAlarm,
    AlarmAction,
    AlarmLevel,
    AlarmRecord,
    AlarmSettings,
    ArchivedPacket,
    CommandArguments,
    CommandRecord,
    EventSeverity,
    FileTransfer,
    MeasuredOffset,
    ReceivedValue,
    ValueRange,
    YamcsRefused,
    YamcsUnreachable,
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
        self.in_use: ElementSetInUse | None = None
        self.areas: list[AreaOfInterest] | None = []
        self.opportunities: list[ImagingOpportunity] | None = []
        self.predicted: list[PredictedPass] | None = []

    def element_set_age(self) -> ElementSetAge | None:
        return self.age

    def element_set_in_use(self) -> ElementSetInUse | None:
        return self.in_use

    def areas_of_interest(self) -> list[AreaOfInterest] | None:
        return self.areas

    def imaging_opportunities(self) -> list[ImagingOpportunity] | None:
        return self.opportunities

    def passes(self) -> list[PredictedPass] | None:
        return self.predicted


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
        self.offset: MeasuredOffset | None = None
        self.offsets_set: list[float] = []
        self.packets: dict[str, list[tuple[ArchivedPacket, dict[str, object]]]] | None = {}
        self.extracted = 0
        self.transfers: list[FileTransfer] | None = []
        self.resumed: list[str] = []
        self.sent: list[tuple[str, dict[str, str]]] = []
        """The Automatic Pass's Commands, each with its arguments, in the order sent."""
        self.accepts_commands = True
        self.rejected: list[str] = []
        """The held Commands taken out of the next-pass queue, by id."""
        self.newest_dumped: datetime | None = None
        """When the newest dumped sample was recorded; None when none ever came down."""
        self.archive_readable = True
        self.issued: list[tuple[str, CommandArguments, datetime | None]] = []
        self.issued_by: list[MadeBy | None] = []
        self.released: list[str] = []
        self.alarm_changes: list[tuple[ActiveAlarm, AlarmAction, AlarmSettings]] = []
        self.refuses: str | None = None
        """Yamcs's reason for refusing whatever the Operator asks; None takes it."""
        self.unreachable = False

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

    def onboard_offset(self) -> MeasuredOffset | None:
        return self.offset

    def set_onboard_offset(self, seconds: float) -> bool:
        self.offsets_set.append(seconds)
        return True

    def packets_since(self, name: str, start: datetime) -> list[ArchivedPacket] | None:
        if self.packets is None:
            return None
        return [packet for packet, _ in self.packets.get(name, []) if packet.generated_at >= start]

    def file_transfers(self, start: datetime) -> list[FileTransfer] | None:
        if self.transfers is None:
            return None
        return [each for each in self.transfers if each.created_at >= start]

    def resume_transfer(self, transfer_id: str) -> bool:
        self.resumed.append(transfer_id)
        if self.transfers is not None:
            self.transfers = [
                each.model_copy(update={"state": "RUNNING"}) if each.id == transfer_id else each
                for each in self.transfers
            ]
        return True

    def extract(self, name: str, packet: ArchivedPacket) -> dict[str, object] | None:
        self.extracted += 1
        return next(
            (values for each, values in (self.packets or {}).get(name, []) if each == packet), None
        )

    def send_automatic(self, name: str, arguments: dict[str, str], station: str) -> str | None:
        if not self.accepts_commands or self.commands is None:
            return None
        self.sent.append((name, arguments))
        command_id = f"{len(self.sent)}-automatic-pass"
        self.commands.append(
            CommandRecord(
                id=command_id,
                name=name,
                arguments=list(arguments.values()),
                sent_at=self.now(),
                outcome=None,
                message=None,
                waiting_in_queue=False,
                origin="automatic-pass",
                station=station,
            )
        )
        return command_id

    def reject_held(self, command_ids: list[str]) -> bool:
        self.rejected.extend(command_ids)
        if self.commands is not None:
            self.commands = [
                each.model_copy(update={"outcome": "REMOVED", "waiting_in_queue": False})
                if each.id in command_ids
                else each
                for each in self.commands
            ]
        return True

    def newest_dumped_in(self, start: datetime, end: datetime) -> datetime | None:
        if not self.archive_readable:
            return None
        if self.newest_dumped is None or not start <= self.newest_dumped < end:
            return start
        return self.newest_dumped

    def _asked(self) -> None:
        if self.unreachable:
            raise YamcsUnreachable("Yamcs isn't responding.")
        if self.refuses is not None:
            raise YamcsRefused(self.refuses)

    def issue(
        self,
        name: str,
        arguments: CommandArguments,
        run_at: datetime | None,
        *,
        by: MadeBy | None,
    ) -> str:
        self._asked()
        self.issued.append((name, arguments, run_at))
        self.issued_by.append(by)
        command_id = f"{len(self.issued)}-operator"
        self.held = {*(self.held or ()), command_id}
        return command_id

    def _take_held(self, command_id: str) -> None:
        self._asked()
        if command_id not in (self.held or ()):
            raise YamcsRefused("That Command isn't in the next-pass queue any more.")
        self.held = (self.held or set()) - {command_id}

    def release_held(self, command_id: str) -> None:
        self._take_held(command_id)
        self.released.append(command_id)

    def remove_held(self, command_id: str) -> None:
        self._take_held(command_id)
        self.rejected.append(command_id)

    def change_alarm(
        self, alarm: ActiveAlarm, action: AlarmAction, settings: AlarmSettings
    ) -> None:
        self._asked()
        self.alarm_changes.append((alarm, action, settings))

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


class FakeScenarioServices:
    """Scenario services that record each call and keep a run's clock a test moves by hand."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.down = False
        self.loaded: list[dict] = []
        self.clock_now: SimulatorClock | None = None
        self.windows: list[tuple[datetime, datetime]] | None = None
        self.scheduled: list[dict] = []
        self.fail_on: str | None = None
        """The one call that fails, as if its service were down."""

    def _call(self, *call: object) -> None:
        if self.down or call[0] == self.fail_on:
            raise ScenarioServiceError("down")
        self.calls.append(call)

    def clear_archive(self) -> None:
        self._call("clear_archive")

    def load(self, start: dict) -> None:
        self.loaded.append(start)
        self._call("load", start["epoch"], start["mode"])
        epoch = datetime.fromisoformat(start["epoch"])
        self.clock_now = SimulatorClock(epoch, speed=1, speed_in_force=1, paused=False, held=False)

    def set_yamcs_time(self, scenario_time: datetime, speed: int) -> None:
        self._call("set_yamcs_time", scenario_time.isoformat(), speed)

    def set_clock(self, *, speed: int, paused: bool) -> None:
        self._call("set_clock", speed, paused)
        assert self.clock_now is not None
        in_force = 0 if paused else 1 if self.clock_now.held else speed
        self.clock_now = replace(
            self.clock_now, speed=speed, paused=paused, speed_in_force=in_force
        )

    def predicted_windows(self) -> list[tuple[datetime, datetime]] | None:
        if self.down:
            raise ScenarioServiceError("down")
        return self.windows

    def set_windows(self, windows: list[tuple[datetime, datetime]]) -> None:
        self._call("set_windows", len(windows))

    def schedule_faults(self, faults: list[dict]) -> None:
        self._call("schedule_faults", [each["fault"]["kind"] for each in faults])
        self.scheduled = faults

    def inject_fault(self, fault_id: int, fault: dict) -> datetime:
        self._call("inject_fault", fault_id, fault["kind"])
        assert self.clock_now is not None
        return self.clock_now.utc

    def clear_fault(self, fault_id: int, fault: dict) -> datetime:
        self._call("clear_fault", fault_id)
        assert self.clock_now is not None
        return self.clock_now.utc

    def hold(self, held: bool) -> None:
        """Hold the clock at 1x, as a Pass would, or let it go."""
        assert self.clock_now is not None
        speed = self.clock_now.speed
        in_force = 0 if self.clock_now.paused else 1 if held else speed
        self.clock_now = replace(self.clock_now, held=held, speed_in_force=in_force)

    def clock(self) -> SimulatorClock | None:
        if self.down:
            raise ScenarioServiceError("down")
        return self.clock_now

    def end(self) -> None:
        self._call("end")
        self.clock_now = None

    def advance(self, by: timedelta) -> None:
        """Move the run's clock on, as the Simulator would."""
        assert self.clock_now is not None
        self.clock_now = replace(self.clock_now, utc=self.clock_now.utc + by)


class FakeCloudCover:
    """Open-Meteo, with the hourly cloud cover a test sets for each place and day.

    A place and day it has no answer for is answered as Open-Meteo can't be reached.
    """

    def __init__(self) -> None:
        self.answers: dict[tuple[Place, date], dict[datetime, float]] = {}
        self.asked: list[tuple[Place, date]] = []

    def hourly_cloud_cover(self, place: Place, day: date) -> dict[datetime, float] | None:
        self.asked.append((place, day))
        return self.answers.get((place, day))


class FakeSentinel2:
    """Earth Search and its scenes, with what a test sets; None is unreachable."""

    def __init__(self) -> None:
        self.scenes: list[Scene] | None = []
        self.searched: list[tuple[ImageFootprint, datetime]] = []
        self.whole_year = True
        self.read: list[list[str]] = []
        self.before_reading: Callable[[], object] = lambda: None
        """Called as a scene is read: a test can wait in it, or raise."""

    def clear_scenes(self, footprint: ImageFootprint, captured_at: datetime) -> ClearScenes | None:
        self.searched.append((footprint, captured_at))
        return None if self.scenes is None else ClearScenes(self.scenes, self.whole_year)

    def read_view(self, scene_urls: list[str], footprint: ImageFootprint) -> SentinelView:
        self.read.append(scene_urls)
        self.before_reading()
        return SentinelView(
            picture=b"a WebP of " + " ".join(scene_urls).encode(), metres_per_pixel=10.0
        )
