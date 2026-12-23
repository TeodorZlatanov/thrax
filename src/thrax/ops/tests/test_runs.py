"""Procedure runs: one at a time, one step at a time, stored as they go and kept once done."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations
from thrax.ops.yamcs_client import CommandRecord, ReceivedValue

START = datetime(2026, 10, 30, 14, 2, 11, tzinfo=UTC)

CHECKLIST = """\
id: checklist
title: Checklist
version: 2
purpose: Three things to do.
steps:
  - instruction: Look at the battery.
  - instruction: Look at the Mode.
  - instruction: Write a note.
"""


CHECKS = """\
id: checks
title: Checks
version: 1
purpose: Two Telemetry checks.
steps:
  - check: { parameter: BAT_SOC, min: 30 }
  - check: { parameter: OBC_MODE, labels: [NOMINAL] }
"""


COMMANDS = """\
id: commands
title: Commands
version: 1
purpose: Two Commands.
steps:
  - command: { name: PING }
  - command: { name: SET_MODE, args: { mode: NOMINAL } }
"""


def ping(command_id: str, at: datetime, outcome=None) -> CommandRecord:
    return CommandRecord(
        id=command_id,
        name="PING",
        arguments=[],
        sent_at=at,
        outcome=outcome,
        message=None,
        waiting_in_queue=False,
    )


class Clock:
    """A clock a test moves by hand."""

    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def advance(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)


@pytest.fixture
def procedures(tmp_path: Path) -> Path:
    (tmp_path / "checklist.yaml").write_text(CHECKLIST, encoding="utf-8")
    (tmp_path / "other.yaml").write_text(
        CHECKLIST.replace("checklist", "other").replace("Checklist", "Other"), encoding="utf-8"
    )
    (tmp_path / "checks.yaml").write_text(CHECKS, encoding="utf-8")
    (tmp_path / "commands.yaml").write_text(COMMANDS, encoding="utf-8")
    (tmp_path / "broken.yaml").write_text(
        CHECKLIST.replace("checklist", "broken").replace("instruction: Look at the Mode.", "x: 1"),
        encoding="utf-8",
    )
    return tmp_path


def ops(database_url: str, procedures: Path, clock: Clock, yamcs: FakeYamcs | None = None):
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs or FakeYamcs(clock),
            now=clock,
            procedures_directory=procedures,
        )
    )


def procedure_entries(client: TestClient) -> list[tuple[str, str, str | None]]:
    entries = client.get("/logbook", params={"day": "2026-10-30", "kind": "procedure"}).json()
    return [(entry["at"], entry["text"], entry["subject_id"]) for entry in reversed(entries)]


def test_the_procedures_are_listed_with_the_broken_one_and_its_problem(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        listed = client.get("/procedures").json()

    assert [(each["id"], each["problem"]) for each in listed] == [
        ("broken", "step 2 has no kind"),
        ("checklist", None),
        ("checks", None),
        ("commands", None),
        ("other", None),
    ]
    assert listed[1]["steps"][0] == {
        "kind": "instruction",
        "text": "Look at the battery.",
        "note": None,
    }


def test_a_run_goes_step_by_step_to_completed_and_the_logbook_records_it(database_url, procedures):
    clock = Clock(START)
    with ops(database_url, procedures, clock) as client:
        started = client.post("/procedures/checklist/runs")
        run_id = started.json()["id"]
        clock.advance(30)
        client.post(f"/runs/{run_id}/steps/0/sign-off", json={})
        clock.advance(30)
        skipped = client.post(f"/runs/{run_id}/steps/1/skip", json={"reason": "  In safe mode "})
        clock.advance(30)
        finished = client.post(f"/runs/{run_id}/steps/2/sign-off", json={})
        entries = procedure_entries(client)
        active = client.get("/runs/active").json()

    assert started.status_code == 201
    assert started.json()["outcome"] == "ACTIVE"
    assert started.json()["step_records"] == [
        {
            "index": 0,
            "opened_at": "2026-10-30T14:02:11Z",
            "done_at": None,
            "outcome": None,
            "reason": None,
            "value": None,
            "command_id": None,
            "command_outcome": None,
            "by": None,
        }
    ]
    assert skipped.json()["step_records"][1]["reason"] == "In safe mode"
    run = finished.json()
    assert (run["outcome"], run["ended_at"]) == ("COMPLETED", "2026-10-30T14:03:41Z")
    assert [(each["outcome"], each["done_at"]) for each in run["step_records"]] == [
        ("SIGNED OFF", "2026-10-30T14:02:41Z"),
        ("SKIPPED", "2026-10-30T14:03:11Z"),
        ("SIGNED OFF", "2026-10-30T14:03:41Z"),
    ]
    assert entries == [
        ("2026-10-30T14:02:11Z", "Procedure started · Checklist v2", str(run_id)),
        (
            "2026-10-30T14:03:41Z",
            "Procedure COMPLETED · Checklist v2 · 3 steps, 1 skipped",
            str(run_id),
        ),
    ]
    assert active is None


def test_only_one_run_is_active_at_a_time(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        client.post("/procedures/checklist/runs")
        second = client.post("/procedures/other/runs")

    assert second.status_code == 409
    assert second.json()["detail"] == "Finish or abort Checklist first."


def test_a_change_to_a_step_that_isnt_current_is_refused_and_changes_nothing(
    database_url, procedures
):
    with ops(database_url, procedures, Clock(START)) as client:
        run_id = client.post("/procedures/checklist/runs").json()["id"]
        client.post(f"/runs/{run_id}/steps/0/sign-off", json={})
        again = client.post(f"/runs/{run_id}/steps/0/sign-off", json={})
        ahead = client.post(f"/runs/{run_id}/steps/2/skip", json={"reason": "Done already"})
        past_the_end = client.post(f"/runs/{run_id}/steps/9/sign-off", json={})
        run = client.get(f"/runs/{run_id}").json()

    assert (again.status_code, again.json()["detail"]) == (
        409,
        "Step 1 isn't the current step; step 2 is",
    )
    assert ahead.status_code == 409
    assert past_the_end.status_code == 409
    assert [each["outcome"] for each in run["step_records"]] == ["SIGNED OFF", None]


def test_skip_and_abort_need_a_reason(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        run_id = client.post("/procedures/checklist/runs").json()["id"]
        empty = client.post(f"/runs/{run_id}/steps/0/skip", json={"reason": "   "})
        missing = client.post(f"/runs/{run_id}/abort", json={})
        run = client.get(f"/runs/{run_id}").json()

    assert (empty.status_code, missing.status_code) == (422, 422)
    assert run["outcome"] == "ACTIVE"


def test_an_aborted_run_ends_with_its_reason_and_takes_no_more_changes(database_url, procedures):
    clock = Clock(START)
    with ops(database_url, procedures, clock) as client:
        run_id = client.post("/procedures/checklist/runs").json()["id"]
        client.post(f"/runs/{run_id}/steps/0/sign-off", json={})
        clock.advance(60)
        aborted = client.post(f"/runs/{run_id}/abort", json={"reason": "No Pass long enough"})
        after = client.post(f"/runs/{run_id}/steps/1/sign-off", json={})
        again = client.post(f"/runs/{run_id}/abort", json={"reason": "Twice"})
        entries = procedure_entries(client)
        next_run = client.post("/procedures/other/runs")

    run = aborted.json()
    assert (run["outcome"], run["reason"], run["ended_at"]) == (
        "ABORTED",
        "No Pass long enough",
        "2026-10-30T14:03:11Z",
    )
    assert run["step_records"][-1]["outcome"] is None
    assert (after.status_code, after.json()["detail"]) == (409, "The run has ended ABORTED")
    assert again.status_code == 409
    assert entries[-1] == (
        "2026-10-30T14:03:11Z",
        "Procedure ABORTED · Checklist v2 · at step 2: No Pass long enough",
        str(run_id),
    )
    assert next_run.status_code == 201


def test_a_restart_opens_the_run_on_the_same_step(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        run_id = client.post("/procedures/checklist/runs").json()["id"]
        client.post(f"/runs/{run_id}/steps/0/sign-off", json={})

    with ops(database_url, procedures, Clock(START + timedelta(hours=1))) as client:
        active = client.get("/runs/active").json()

    assert active["id"] == run_id
    assert [each["outcome"] for each in active["step_records"]] == ["SIGNED OFF", None]


def test_a_procedure_that_cant_be_run_or_doesnt_exist_isnt_started(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        broken = client.post("/procedures/broken/runs")
        unknown = client.post("/procedures/nothing/runs")
        missing_run = client.get("/runs/99")

    assert (broken.status_code, broken.json()["detail"]) == (
        422,
        "Can't be run: step 2 has no kind",
    )
    assert unknown.status_code == 404
    assert missing_run.status_code == 404


def test_the_database_refuses_to_change_a_finished_run(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        run_id = client.post("/procedures/checklist/runs").json()["id"]
        client.post(f"/runs/{run_id}/abort", json={"reason": "Practice"})

    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never changed"),
    ):
        connection.execute("UPDATE procedure_run SET reason = 'Rewritten' WHERE id = %s", (run_id,))


def test_a_check_waits_past_a_value_received_before_it_opened(database_url, procedures):
    clock = Clock(START)
    yamcs = FakeYamcs(clock)
    yamcs.received["BAT_SOC"] = ReceivedValue(value=96.5, received_at=START - timedelta(hours=2))
    with ops(database_url, procedures, clock, yamcs) as client:
        run = client.post("/procedures/checks/runs").json()
        refused = client.post(f"/runs/{run['id']}/steps/0/sign-off", json={})
        active = client.get("/runs/active").json()

    assert run["reading"] == {"value": None, "received_at": None, "outcome": None}
    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "No value received after 14:02:11 UTC yet",
    )
    assert active["step_records"][0]["outcome"] is None


def test_a_check_passes_on_the_first_fresh_value_and_records_it(database_url, procedures):
    clock = Clock(START)
    yamcs = FakeYamcs(clock)
    with ops(database_url, procedures, clock, yamcs) as client:
        run_id = client.post("/procedures/checks/runs").json()["id"]
        clock.advance(20)
        yamcs.received["BAT_SOC"] = ReceivedValue(value=88.25, received_at=clock.at)
        active = client.get("/runs/active").json()
        signed = client.post(f"/runs/{run_id}/steps/0/sign-off", json={}).json()

    assert active["reading"] == {
        "value": "88.25",
        "received_at": "2026-10-30T14:02:31Z",
        "outcome": "PASS",
    }
    assert (signed["step_records"][0]["outcome"], signed["step_records"][0]["value"]) == (
        "PASS",
        "88.25",
    )
    # The next check opened when this one was signed off, so the same value can't pass it.
    assert signed["reading"]["outcome"] is None


def test_a_check_fails_on_a_value_out_of_range(database_url, procedures):
    clock = Clock(START)
    yamcs = FakeYamcs(clock)
    with ops(database_url, procedures, clock, yamcs) as client:
        run_id = client.post("/procedures/checks/runs").json()["id"]
        clock.advance(20)
        yamcs.received["BAT_SOC"] = ReceivedValue(value=18.2, received_at=clock.at)
        signed = client.post(f"/runs/{run_id}/steps/0/sign-off", json={}).json()

    assert (signed["step_records"][0]["outcome"], signed["step_records"][0]["value"]) == (
        "FAIL",
        "18.2",
    )
    assert signed["outcome"] == "ACTIVE"


def test_a_check_with_no_fresh_value_fails_only_when_asked(database_url, procedures):
    clock = Clock(START)
    with ops(database_url, procedures, clock) as client:
        run_id = client.post("/procedures/checks/runs").json()["id"]
        clock.advance(20)
        failed = client.post(f"/runs/{run_id}/steps/0/sign-off", json={"fail": True}).json()

    record = failed["step_records"][0]
    assert (record["outcome"], record["value"], record["done_at"]) == (
        "FAIL",
        None,
        "2026-10-30T14:02:31Z",
    )


def test_an_enumeration_check_passes_on_its_label(database_url, procedures):
    clock = Clock(START)
    yamcs = FakeYamcs(clock)
    with ops(database_url, procedures, clock, yamcs) as client:
        run_id = client.post("/procedures/checks/runs").json()["id"]
        client.post(f"/runs/{run_id}/steps/0/skip", json={"reason": "Battery read on S8"})
        clock.advance(10)
        yamcs.received["OBC_MODE"] = ReceivedValue(value="NOMINAL", received_at=clock.at)
        done = client.post(f"/runs/{run_id}/steps/1/sign-off", json={}).json()

    assert done["outcome"] == "COMPLETED"
    assert done["step_records"][1]["value"] == "NOMINAL"
    assert done["reading"] is None


def test_a_command_step_signs_off_only_once_its_verification_has_ended(database_url, procedures):
    clock = Clock(START)
    yamcs = FakeYamcs(clock)
    with ops(database_url, procedures, clock, yamcs) as client:
        run_id = client.post("/procedures/commands/runs").json()["id"]
        unsent = client.post(f"/runs/{run_id}/steps/0/sign-off", json={})
        clock.advance(5)
        yamcs.commands = [ping("ping-1", clock.at)]
        recorded = client.put(f"/runs/{run_id}/steps/0/command", json={"command_id": "ping-1"})
        pending = client.post(f"/runs/{run_id}/steps/0/sign-off", json={})
        yamcs.commands = [ping("ping-1", clock.at, "COMPLETED")]
        clock.advance(5)
        signed = client.post(f"/runs/{run_id}/steps/0/sign-off", json={}).json()

    assert (unsent.status_code, unsent.json()["detail"]) == (409, "Send the Command first")
    assert recorded.json()["step_records"][0]["command_id"] == "ping-1"
    assert (pending.status_code, pending.json()["detail"]) == (
        409,
        "The Command's verification hasn't ended yet",
    )
    record = signed["step_records"][0]
    assert (record["outcome"], record["command_id"], record["command_outcome"]) == (
        "SIGNED OFF",
        "ping-1",
        "COMPLETED",
    )


def test_a_command_that_times_out_signs_off_as_failed_and_the_run_carries_on(
    database_url, procedures
):
    clock = Clock(START)
    yamcs = FakeYamcs(clock)
    with ops(database_url, procedures, clock, yamcs) as client:
        run_id = client.post("/procedures/commands/runs").json()["id"]
        yamcs.commands = [ping("ping-1", clock.at, "TIMED OUT")]
        client.put(f"/runs/{run_id}/steps/0/command", json={"command_id": "ping-1"})
        signed = client.post(f"/runs/{run_id}/steps/0/sign-off", json={}).json()

    record = signed["step_records"][0]
    assert (record["outcome"], record["command_outcome"]) == ("FAILED", "TIMED OUT")
    assert (signed["outcome"], signed["step_records"][-1]["index"]) == ("ACTIVE", 1)


def test_a_command_step_keeps_the_first_command_it_sent(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        run_id = client.post("/procedures/commands/runs").json()["id"]
        client.put(f"/runs/{run_id}/steps/0/command", json={"command_id": "ping-1"})
        again = client.put(f"/runs/{run_id}/steps/0/command", json={"command_id": "ping-1"})
        other = client.put(f"/runs/{run_id}/steps/0/command", json={"command_id": "ping-2"})
        later = client.put(f"/runs/{run_id}/steps/1/command", json={"command_id": "mode-1"})

    assert again.status_code == 200
    assert (other.status_code, other.json()["detail"]) == (409, "Step 1 already sent ping-1")
    assert later.status_code == 409


def test_a_command_step_waits_while_yamcs_cant_be_read(database_url, procedures):
    clock = Clock(START)
    yamcs = FakeYamcs(clock)
    with ops(database_url, procedures, clock, yamcs) as client:
        run_id = client.post("/procedures/commands/runs").json()["id"]
        client.put(f"/runs/{run_id}/steps/0/command", json={"command_id": "ping-1"})
        yamcs.commands = None
        refused = client.post(f"/runs/{run_id}/steps/0/sign-off", json={})

    assert refused.status_code == 409


def test_the_newest_runs_come_first_and_each_procedure_shows_its_last(database_url, procedures):
    clock = Clock(START)
    with ops(database_url, procedures, clock) as client:
        first = client.post("/procedures/checklist/runs").json()["id"]
        client.post(f"/runs/{first}/abort", json={"reason": "Practice"})
        clock.advance(60)
        second = client.post("/procedures/other/runs").json()["id"]
        clock.advance(60)
        client.post(f"/runs/{second}/abort", json={"reason": "Again"})
        clock.advance(60)
        third = client.post("/procedures/checklist/runs").json()["id"]
        newest = client.get("/runs", params={"limit": 2}).json()
        listed = {each["id"]: each["last_run"] for each in client.get("/procedures").json()}

    assert [(run["id"], run["outcome"]) for run in newest] == [
        (third, "ACTIVE"),
        (second, "ABORTED"),
    ]
    assert newest[1] == {
        "id": second,
        "procedure_id": "other",
        "version": 2,
        "title": "Other",
        "started_at": "2026-10-30T14:03:11Z",
        "ended_at": "2026-10-30T14:04:11Z",
        "outcome": "ABORTED",
        "reason": "Again",
    }
    assert listed["checklist"]["id"] == third
    assert listed["other"]["id"] == second
    assert listed["checks"] is None


def test_a_finished_run_reads_the_same_after_its_file_changes(database_url, procedures):
    with ops(database_url, procedures, Clock(START)) as client:
        run_id = client.post("/procedures/checklist/runs").json()["id"]
        before = client.post(f"/runs/{run_id}/abort", json={"reason": "Practice"}).json()

    (procedures / "checklist.yaml").write_text(
        CHECKLIST.replace("version: 2", "version: 3").replace("Write a note.", "Write two notes."),
        encoding="utf-8",
    )
    with ops(database_url, procedures, Clock(START + timedelta(days=1))) as client:
        after = client.get(f"/runs/{run_id}").json()
        listed = next(
            each for each in client.get("/procedures").json() if each["id"] == "checklist"
        )

    assert after == before
    assert (after["version"], after["steps"][2]["text"]) == (2, "Write a note.")
    assert (listed["version"], listed["steps"][2]["text"]) == (3, "Write two notes.")
