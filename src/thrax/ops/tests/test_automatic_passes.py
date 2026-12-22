"""Automatic Passes: PING and DUMP at each Pass of a spacecraft nobody flies, and nothing more."""

from datetime import UTC, datetime, timedelta

from thrax.ops.automatic_passes import AutomaticPassWatcher
from thrax.ops.stations_client import FinishedPass, InContact
from thrax.ops.tests.fakes import FakeStations, FakeYamcs
from thrax.ops.yamcs_client import CommandRecord, MeasuredOffset

AOS = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)


class Clock:
    """The Sim Clock, moved by hand."""

    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def advance(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)


def _uplink(*, frames: int = 12, aos: datetime = AOS, station: str = "Svalbard") -> InContact:
    return InContact(
        station_id=station.lower(),
        station_name=station,
        aos=aos,
        frames_received=frames,
        carries_commands=True,
    )


class Pass:
    """One spacecraft's Pass over Svalbard, with its watcher and what it sees."""

    def __init__(self, *, switch: bool = True, procedure_active: bool = False) -> None:
        self.clock = Clock(AOS + timedelta(seconds=20))
        self.stations = FakeStations()
        self.stations.contact = [_uplink()]
        self.yamcs = FakeYamcs(self.clock)
        self.switch = switch
        self.procedure_active = procedure_active
        self.watcher = self.new_watcher()

    def new_watcher(self) -> AutomaticPassWatcher:
        return AutomaticPassWatcher(
            switch=lambda: self.switch,
            stations=self.stations,
            yamcs=self.yamcs,
            procedure_active=lambda: self.procedure_active,
            now=self.clock,
        )

    def check_for(self, seconds: float) -> None:
        """Let `seconds` go by, checking every 5 seconds as `ops` does."""
        for _ in range(int(seconds // 5)):
            self.watcher.check()
            self.clock.advance(5)
        self.watcher.check()


def test_ping_goes_up_a_minute_after_the_passs_first_telemetry() -> None:
    a_pass = Pass()

    a_pass.check_for(55)
    assert a_pass.yamcs.sent == []

    a_pass.check_for(5)
    assert a_pass.yamcs.sent == [("PING", {})]


def _complete(yamcs: FakeYamcs, name: str, outcome: str = "COMPLETED") -> None:
    """End the Command `name`'s verification as the spacecraft's reports would."""
    assert yamcs.commands is not None
    yamcs.commands = [
        each.model_copy(update={"outcome": outcome}) if each.name == name else each
        for each in yamcs.commands
    ]


def test_dump_follows_a_completed_ping_from_just_after_the_newest_dumped_sample() -> None:
    a_pass = Pass()
    a_pass.yamcs.newest_dumped = datetime(2026, 12, 22, 8, 31, tzinfo=UTC)
    a_pass.check_for(60)
    a_pass.check_for(20)
    assert a_pass.yamcs.sent == [("PING", {})]

    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(5)
    _complete(a_pass.yamcs, "DUMP")
    a_pass.check_for(120)

    assert a_pass.yamcs.sent == [
        ("PING", {}),
        ("DUMP", {"from": "2026-12-22T08:31:01Z", "to": "2026-12-22T10:01:40Z"}),
    ]


def _by_hand(yamcs: FakeYamcs, at: datetime, *, held: bool = False) -> None:
    """A Command from the browser: sent at `at`, or left in the next-pass queue."""
    assert yamcs.commands is not None
    yamcs.commands.append(
        CommandRecord(
            id=f"{len(yamcs.commands)}-172.26.0.16-1",
            name="SET_MODE",
            arguments=["NOMINAL"],
            sent_at=at,
            outcome=None if held else "COMPLETED",
            message=None,
            waiting_in_queue=held,
            origin="172.26.0.16",
        )
    )


def test_a_command_sent_by_hand_in_the_pass_keeps_the_automatic_pass_out() -> None:
    a_pass = Pass()
    _by_hand(a_pass.yamcs, AOS + timedelta(seconds=40))

    a_pass.check_for(300)

    assert a_pass.yamcs.sent == []


def test_a_command_held_for_the_next_pass_does_not_keep_it_out() -> None:
    a_pass = Pass()
    _by_hand(a_pass.yamcs, AOS + timedelta(seconds=40), held=True)

    a_pass.check_for(60)

    assert a_pass.yamcs.sent == [("PING", {})]


def test_with_the_switch_off_nothing_is_sent() -> None:
    a_pass = Pass(switch=False)

    a_pass.check_for(300)

    assert a_pass.yamcs.sent == []


def test_nothing_is_sent_while_a_procedure_runs_on_the_spacecraft() -> None:
    a_pass = Pass(procedure_active=True)

    a_pass.check_for(300)

    assert a_pass.yamcs.sent == []


def test_a_ping_that_timed_out_sends_no_dump_and_waits_for_the_next_pass() -> None:
    a_pass = Pass()
    a_pass.check_for(60)

    _complete(a_pass.yamcs, "PING", "TIMED OUT")
    a_pass.check_for(300)

    assert a_pass.yamcs.sent == [("PING", {})]


def test_turning_the_switch_off_during_the_pass_sends_nothing_more() -> None:
    a_pass = Pass()
    a_pass.check_for(60)

    a_pass.switch = False
    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(300)

    assert a_pass.yamcs.sent == [("PING", {})]


def test_a_restart_of_ops_during_the_pass_sends_nothing_twice() -> None:
    a_pass = Pass()
    a_pass.check_for(60)
    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(5)
    _complete(a_pass.yamcs, "DUMP")

    a_pass.watcher = a_pass.new_watcher()
    a_pass.check_for(300)

    assert [name for name, _ in a_pass.yamcs.sent] == ["PING", "DUMP"]


def test_no_dump_when_nothing_was_recorded_since_the_newest_dumped_sample() -> None:
    a_pass = Pass()
    a_pass.yamcs.newest_dumped = AOS + timedelta(seconds=30)
    a_pass.check_for(60)

    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(5)

    assert a_pass.yamcs.sent == [("PING", {})]


def test_a_dump_never_asks_for_more_than_the_store_holds() -> None:
    a_pass = Pass()
    a_pass.check_for(60)

    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(5)

    assert a_pass.yamcs.sent[1] == (
        "DUMP",
        {"from": "2026-12-15T10:01:21Z", "to": "2026-12-22T10:01:20Z"},
    )


def test_the_next_pass_has_an_automatic_pass_of_its_own() -> None:
    a_pass = Pass()
    a_pass.check_for(60)
    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(5)

    a_pass.stations.contact = []
    a_pass.check_for(5)
    a_pass.clock.advance(95 * 60)
    a_pass.stations.contact = [_uplink(aos=a_pass.clock.at)]
    a_pass.check_for(60)

    assert [name for name, _ in a_pass.yamcs.sent] == ["PING", "DUMP", "PING"]


def test_nothing_is_sent_without_telemetry_or_through_a_station_that_cannot_transmit() -> None:
    silent, receive_only = Pass(), Pass()
    silent.stations.contact = [_uplink(frames=0)]
    receive_only.stations.contact = [_uplink().model_copy(update={"carries_commands": False})]

    silent.check_for(300)
    receive_only.check_for(300)

    assert silent.yamcs.sent == receive_only.yamcs.sent == []


def test_an_automatic_command_left_held_is_taken_out_and_not_sent_again() -> None:
    a_pass = Pass()
    assert a_pass.yamcs.commands is not None
    a_pass.yamcs.commands.append(
        CommandRecord(
            id="1-automatic-pass-1",
            name="PING",
            arguments=[],
            sent_at=AOS - timedelta(hours=2),
            outcome=None,
            message=None,
            waiting_in_queue=True,
            origin="automatic-pass",
        )
    )

    a_pass.check_for(5)

    assert a_pass.yamcs.rejected == ["1-automatic-pass-1"]


def test_a_ping_that_failed_sends_no_dump() -> None:
    a_pass = Pass()
    a_pass.check_for(60)

    _complete(a_pass.yamcs, "PING", "FAILED")
    a_pass.check_for(300)

    assert a_pass.yamcs.sent == [("PING", {})]


def test_a_command_queued_and_removed_by_hand_does_not_keep_it_out() -> None:
    a_pass = Pass()
    _by_hand(a_pass.yamcs, AOS + timedelta(seconds=40), held=True)
    assert a_pass.yamcs.commands is not None
    a_pass.yamcs.commands[-1] = a_pass.yamcs.commands[-1].model_copy(
        update={"outcome": "REMOVED", "waiting_in_queue": False}
    )

    a_pass.check_for(60)

    assert a_pass.yamcs.sent == [("PING", {})]


def test_a_new_uplink_station_in_the_same_contact_is_the_same_pass() -> None:
    a_pass = Pass()
    a_pass.check_for(60)
    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(5)
    _complete(a_pass.yamcs, "DUMP")

    a_pass.stations.contact = [_uplink(aos=a_pass.clock.at, station="Plana")]
    a_pass.check_for(300)

    assert [name for name, _ in a_pass.yamcs.sent] == ["PING", "DUMP"]


def test_a_dump_ends_at_the_onboard_clock_and_waits_for_a_new_sample_by_it() -> None:
    behind, nothing_new = Pass(), Pass()
    for each in (behind, nothing_new):
        each.yamcs.offset = MeasuredOffset(seconds=-30.0, received_at=AOS)
    behind.yamcs.newest_dumped = datetime(2026, 12, 22, 8, 31, tzinfo=UTC)
    nothing_new.yamcs.newest_dumped = AOS - timedelta(seconds=20)

    for each in (behind, nothing_new):
        each.check_for(60)
        _complete(each.yamcs, "PING")
        each.check_for(5)

    assert behind.yamcs.sent[1] == (
        "DUMP",
        {"from": "2026-12-22T08:31:01Z", "to": "2026-12-22T10:00:50Z"},
    )
    assert nothing_new.yamcs.sent == [("PING", {})]


def test_a_restart_after_a_change_of_station_in_the_contact_sends_nothing_twice() -> None:
    a_pass = Pass()
    a_pass.check_for(60)
    _complete(a_pass.yamcs, "PING")
    a_pass.check_for(5)
    _complete(a_pass.yamcs, "DUMP")
    plana_aos = a_pass.clock.at
    a_pass.stations.contact = [_uplink(aos=plana_aos, station="Plana")]
    a_pass.check_for(30)
    a_pass.stations.passes = [
        FinishedPass(
            station_id="svalbard",
            station_name="Svalbard",
            aos=AOS,
            los=a_pass.clock.at,
            frames_received=400,
            frames_lost=0,
            best_link_margin_db=12.0,
            cut=False,
        )
    ]

    a_pass.watcher = a_pass.new_watcher()
    a_pass.check_for(300)

    assert [name for name, _ in a_pass.yamcs.sent] == ["PING", "DUMP"]


def test_a_send_yamcs_does_not_take_is_tried_again_at_the_next_check() -> None:
    a_pass = Pass()
    a_pass.yamcs.accepts_commands = False
    a_pass.check_for(90)
    assert a_pass.yamcs.sent == []

    a_pass.yamcs.accepts_commands = True
    a_pass.check_for(10)

    assert a_pass.yamcs.sent == [("PING", {})]


def test_an_unreadable_archive_holds_the_dump_until_it_can_be_read() -> None:
    a_pass = Pass()
    a_pass.check_for(60)
    _complete(a_pass.yamcs, "PING")
    a_pass.yamcs.archive_readable = False
    a_pass.check_for(30)
    assert a_pass.yamcs.sent == [("PING", {})]

    a_pass.yamcs.archive_readable = True
    a_pass.check_for(5)

    assert [name for name, _ in a_pass.yamcs.sent] == ["PING", "DUMP"]


def test_with_nothing_new_to_dump_the_contact_sends_no_dump_at_all() -> None:
    a_pass = Pass()
    a_pass.yamcs.newest_dumped = AOS + timedelta(seconds=30)
    a_pass.check_for(60)
    _complete(a_pass.yamcs, "PING")

    a_pass.check_for(300)

    assert a_pass.yamcs.sent == [("PING", {})]
