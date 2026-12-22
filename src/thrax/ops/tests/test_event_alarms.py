"""The ops events that raise alarms: stations Offline, the element set stale, a failed Command."""

from datetime import UTC, datetime, timedelta

from thrax.ops.event_alarms import EventWatcher
from thrax.ops.flight_dynamics_client import ElementSetAge
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeStations, FakeYamcs
from thrax.ops.tests.recorded_commands import DUMP_COMPLETED, TX_OFF_REMOVED, TX_ON_TIMED_OUT
from thrax.ops.yamcs_client import command_record

START = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.utc = START

    def __call__(self) -> datetime:
        return self.utc


def watcher(
    stations: FakeStations | None = None,
    flight_dynamics: FakeFlightDynamics | None = None,
    yamcs: FakeYamcs | None = None,
    clock: Clock | None = None,
) -> tuple[EventWatcher, FakeYamcs, Clock]:
    clock = clock or Clock()
    yamcs = yamcs or FakeYamcs(clock)
    return (
        EventWatcher(
            stations or FakeStations(), flight_dynamics or FakeFlightDynamics(), yamcs, clock
        ),
        yamcs,
        clock,
    )


def test_the_stations_go_offline_only_after_a_minute_unanswered_and_come_back_once():
    stations = FakeStations()
    events, yamcs, clock = watcher(stations=stations)
    stations.contact = None

    for seconds in (0, 30, 55):
        clock.utc = START + timedelta(seconds=seconds)
        events.check_stations()
    assert yamcs.events == []

    for seconds in (60, 65, 70):
        clock.utc = START + timedelta(seconds=seconds)
        events.check_stations()
    stations.contact = []
    events.check_stations()
    events.check_stations()

    assert yamcs.events == [
        (
            "CRITICAL",
            "stations-offline",
            "Ground stations Offline: the Ground Station Emulator isn't responding",
        ),
        (
            "INFO",
            "stations-offline",
            "Ground stations back: the Ground Station Emulator answers again",
        ),
    ]


def test_a_short_silence_never_raises_the_alarm():
    stations = FakeStations()
    events, yamcs, clock = watcher(stations=stations)
    stations.contact = None
    events.check_stations()
    stations.contact = []
    clock.utc = START + timedelta(seconds=40)
    events.check_stations()
    stations.contact = None
    clock.utc = START + timedelta(seconds=80)
    events.check_stations()

    assert yamcs.events == []


def test_the_element_set_steps_to_warn_then_alarm_then_back_to_normal():
    flight_dynamics = FakeFlightDynamics()
    events, yamcs, _ = watcher(flight_dynamics=flight_dynamics)

    for age in [
        ElementSetAge(age_hours=20, staleness="nominal"),
        ElementSetAge(age_hours=80, staleness="warning"),
        ElementSetAge(age_hours=81, staleness="warning"),
        ElementSetAge(age_hours=170, staleness="alarm"),
    ]:
        flight_dynamics.age = age
        events.check_element_set()
    flight_dynamics.age = ElementSetAge(age_hours=2, staleness="nominal")
    events.check_element_set()
    events.check_element_set()

    assert yamcs.events == [
        ("WARNING", "element-set-stale", "Element set stale: 3.3 days old"),
        ("CRITICAL", "element-set-stale", "Element set stale: 7.1 days old"),
        ("INFO", "element-set-stale", "Element set fresh: 0.1 days old"),
    ]


def test_no_element_set_raises_nothing():
    flight_dynamics = FakeFlightDynamics()
    flight_dynamics.age = None
    events, yamcs, _ = watcher(flight_dynamics=flight_dynamics)

    events.check_element_set()

    assert yamcs.events == []


def test_each_failed_command_raises_a_warn_once_that_is_back_to_normal_at_once():
    clock = Clock()
    clock.utc = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)
    yamcs = FakeYamcs(clock)
    timed_out = command_record(TX_ON_TIMED_OUT)
    yamcs.commands = [
        command_record(DUMP_COMPLETED),
        timed_out,
        command_record(TX_OFF_REMOVED),
    ]
    events, _, _ = watcher(yamcs=yamcs, clock=clock)

    events.check_commands()
    events.check_commands()

    event_type = f"command-failed-{timed_out.id}"
    assert yamcs.events == [
        ("WARNING", event_type, "Command failed: TX_ON · TIMED OUT"),
        ("INFO", event_type, "Command failed: TX_ON · TIMED OUT"),
    ]


def test_a_restart_finds_what_yamcs_holds_and_posts_nothing_again():
    stations = FakeStations()
    stations.contact = None
    clock = Clock()
    yamcs = FakeYamcs(clock)
    yamcs.commands = [command_record(TX_ON_TIMED_OUT)]
    first, _, _ = watcher(stations=stations, yamcs=yamcs, clock=clock)
    first.check_stations()
    clock.utc = START + timedelta(minutes=2)
    first.check_stations()
    first.check_commands()
    posted = list(yamcs.events)

    again, _, _ = watcher(stations=stations, yamcs=yamcs, clock=clock)
    again.check_stations()
    clock.utc = START + timedelta(minutes=4)
    again.check_stations()
    again.check_commands()

    assert yamcs.events == posted


def test_nothing_is_posted_while_yamcs_cant_be_read():
    stations = FakeStations()
    stations.contact = None
    events, yamcs, clock = watcher(stations=stations)
    yamcs.raised = None

    events.check_stations()
    clock.utc = START + timedelta(minutes=2)
    events.check_stations()

    assert yamcs.events == []


def test_an_automatic_pass_command_that_timed_out_raises_nothing():
    clock = Clock()
    yamcs = FakeYamcs(clock)
    yamcs.commands = [command_record({**TX_ON_TIMED_OUT, "origin": "automatic-pass"})]
    events, _, _ = watcher(yamcs=yamcs, clock=clock)

    events.check_commands()

    assert yamcs.events == []
