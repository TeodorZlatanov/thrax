"""When a spacecraft's ground-contact watchdog runs out, worked out from its Commands."""

from datetime import UTC, datetime, timedelta

import pytest

from thrax.ops.tests.recorded_commands import DUMP_COMPLETED, TX_ON_TIMED_OUT
from thrax.ops.tests.test_command_entries import with_attribute
from thrax.ops.watchdog import watchdog_runs_out_at
from thrax.ops.yamcs_client import CommandRecord, command_record

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)
LONG_AGO = NOW - timedelta(days=200)
WATCHDOG = timedelta(hours=48)


def _command(hours_ago: float, *, accepted: bool) -> CommandRecord:
    return CommandRecord(
        id=f"{hours_ago}",
        name="PING",
        arguments=[],
        sent_at=NOW - timedelta(hours=hours_ago),
        outcome="COMPLETED" if accepted else "TIMED OUT",
        message=None,
        waiting_in_queue=False,
        accepted=accepted,
    )


def _runs_out(*commands: CommandRecord, added_at: datetime = LONG_AGO) -> datetime | None:
    return watchdog_runs_out_at(list(commands), added_at=added_at, watchdog=WATCHDOG, now=NOW)


def test_it_counts_48_hours_from_the_last_accepted_command() -> None:
    commands = [_command(3, accepted=True), _command(20, accepted=True)]

    assert _runs_out(*commands) == NOW + timedelta(hours=45)


def test_a_command_the_spacecraft_never_accepted_doesnt_reset_it() -> None:
    commands = [_command(20, accepted=True), _command(1, accepted=False)]

    assert _runs_out(*commands) == NOW + timedelta(hours=28)


def test_a_spacecraft_just_added_counts_from_when_it_was_added() -> None:
    assert _runs_out(added_at=NOW - timedelta(hours=5)) == NOW + timedelta(hours=43)


@pytest.mark.parametrize("hours_ago", [48, 60])
def test_it_has_run_out_with_no_accepted_command_in_48_hours(hours_ago: float) -> None:
    assert _runs_out(_command(hours_ago, accepted=True)) is None
    assert _runs_out() is None


def test_a_command_counts_as_accepted_by_its_acceptance_report_alone() -> None:
    failed_later = with_attribute(DUMP_COMPLETED, "Verifier_Completion_Status", "NOK")

    assert command_record(DUMP_COMPLETED).accepted
    assert command_record(failed_later).outcome == "FAILED"
    assert command_record(failed_later).accepted
    assert not command_record(TX_ON_TIMED_OUT).accepted
