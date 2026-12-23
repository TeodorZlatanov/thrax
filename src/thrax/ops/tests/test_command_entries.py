"""The Logbook's Command entries, from Yamcs's command history: one each, once verification ends."""

import copy
from collections.abc import Callable
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.command_entries import CommandWatcher
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations
from thrax.ops.tests.recorded_commands import (
    DUMP_COMPLETED,
    DUMP_LOST_TO_A_RESTART,
    TX_OFF_REMOVED,
    TX_ON_TIMED_OUT,
)
from thrax.ops.tests.watched_checks import WatchedChecks
from thrax.ops.yamcs_client import command_record

NOW = datetime(2026, 10, 30, 12, 0, tzinfo=UTC)


def ops(database_url: str, yamcs: FakeYamcs) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs,
            now=lambda: NOW,
            commands_every_s=0.01,
        )
    )


@pytest.fixture
def logged(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[dict]]:
    """Read a day's Command entries, once a new check for them has ended."""
    checks = WatchedChecks(monkeypatch, CommandWatcher, "check")

    def read(client: TestClient, day: str = "2026-10-30") -> list[dict]:
        checks.wait_for_one()
        return client.get("/logbook", params={"day": day, "kind": "command"}).json()

    return read


def without_completion(entry: dict) -> dict:
    """`entry` as it was before its completion report: still on its way."""
    changed = copy.deepcopy(entry)
    changed["attr"] = [a for a in changed["attr"] if "Completion" not in a["name"]]
    return changed


def with_attribute(entry: dict, name: str, value: str) -> dict:
    changed = copy.deepcopy(entry)
    changed["attr"] = [a for a in changed["attr"] if a["name"] != name]
    changed["attr"].append({"name": name, "value": {"type": "STRING", "stringValue": value}})
    return changed


def test_a_completed_command_is_read_with_its_values_and_the_time_it_went_up():
    record = command_record(DUMP_COMPLETED)

    assert record.name == "DUMP"
    assert record.arguments == ["2026-10-30T08:40:00Z", "2026-10-30T09:12:00Z"]
    assert record.sent_at == datetime(2026, 10, 30, 9, 13, 52, 927000, tzinfo=UTC)
    assert (record.outcome, record.message) == ("COMPLETED", None)


def test_timed_out_removed_and_failed_commands_are_read_with_their_outcome():
    failed = with_attribute(DUMP_COMPLETED, "Verifier_Acceptance_Status", "NOK")
    failed = with_attribute(failed, "Verifier_Acceptance_Message", "NOT_ALLOWED_IN_SAFE_MODE")

    assert command_record(TX_ON_TIMED_OUT).outcome == "TIMED OUT"
    assert command_record(TX_OFF_REMOVED).outcome == "REMOVED"
    assert (command_record(failed).outcome, command_record(failed).message) == (
        "FAILED",
        "failed at acceptance: NOT_ALLOWED_IN_SAFE_MODE",
    )


def test_a_command_still_on_its_way_isnt_finished():
    on_its_way = without_completion(DUMP_COMPLETED)

    assert command_record(on_its_way).outcome is None


def test_each_finished_command_gets_one_entry_at_the_time_it_went_up(database_url, logged):
    yamcs = FakeYamcs()
    yamcs.commands = [command_record(DUMP_COMPLETED), command_record(TX_ON_TIMED_OUT)]

    with ops(database_url, yamcs) as client:
        entries = logged(client)

    assert [(entry["at"], entry["text"]) for entry in entries] == [
        (
            "2026-10-30T09:13:52.927000Z",
            "DUMP 2026-10-30T08:40:00Z 2026-10-30T09:12:00Z · COMPLETED",
        ),
        ("2026-10-30T06:01:57.983000Z", "TX_ON · TIMED OUT: no acceptance report"),
    ]
    assert entries[0]["subject_kind"] == "command"
    assert entries[0]["subject_id"] == DUMP_COMPLETED["id"]


def test_a_command_on_its_way_waits_and_is_written_once_it_ends(database_url, logged):
    on_its_way = without_completion(DUMP_COMPLETED)
    yamcs = FakeYamcs()
    yamcs.commands = [command_record(on_its_way)]

    with ops(database_url, yamcs) as client:
        before = logged(client)
        yamcs.commands = [command_record(DUMP_COMPLETED)]
        after = logged(client)

    assert before == []
    assert [entry["text"].split(" · ")[1] for entry in after] == ["COMPLETED"]


def test_a_removed_command_is_logged_and_checking_again_writes_nothing_new(database_url, logged):
    yamcs = FakeYamcs()
    yamcs.commands = [command_record(TX_OFF_REMOVED)]

    with ops(database_url, yamcs) as client:
        first = logged(client, "2026-10-29")
    with ops(database_url, yamcs) as client:
        again = logged(client, "2026-10-29")

    assert [entry["text"] for entry in first] == ["TX_OFF · REMOVED: removed from the queue"]
    assert again == first


def test_yamcs_unreachable_writes_nothing_and_ops_carries_on(database_url, logged):
    yamcs = FakeYamcs()
    yamcs.commands = None

    with ops(database_url, yamcs) as client:
        nothing = logged(client)
        yamcs.commands = [command_record(DUMP_COMPLETED)]
        recovered = logged(client)

    assert nothing == []
    assert len(recovered) == 1


def test_a_queued_command_gone_from_the_queue_was_lost_to_a_restart(database_url, logged):
    lost = command_record(DUMP_LOST_TO_A_RESTART)
    yamcs = FakeYamcs()
    yamcs.commands = [lost]
    yamcs.held = {lost.id}

    with ops(database_url, yamcs) as client:
        still_held = logged(client)
        yamcs.held = set()
        gone = logged(client)

    assert lost.waiting_in_queue
    assert still_held == []
    assert [entry["text"] for entry in gone] == [
        "DUMP 2026-10-30T06:42:00Z 2026-10-30T06:52:33Z · REMOVED: lost when Yamcs restarted"
    ]


def test_an_automatic_pass_command_says_so_in_its_entry(database_url, logged):
    yamcs = FakeYamcs()
    yamcs.commands = [command_record({**DUMP_COMPLETED, "origin": "automatic-pass"})]

    with ops(database_url, yamcs) as client:
        entries = logged(client)

    assert [entry["text"] for entry in entries] == [
        "DUMP 2026-10-30T08:40:00Z 2026-10-30T09:12:00Z · COMPLETED · Automatic Pass"
    ]
