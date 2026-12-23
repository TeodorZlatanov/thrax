"""Who made each record: the account and role the gate names, and nobody where nobody did."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from thrax.made_by import MadeBy
from thrax.ops.alarm_entries import AlarmWatcher
from thrax.ops.app import create_app
from thrax.ops.choice_entries import MadeChoice
from thrax.ops.command_entries import CommandWatcher
from thrax.ops.tests import test_fleet_records as fleet_records
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeScenarioServices, FakeYamcs, NoStations
from thrax.ops.tests.test_handovers import REPORT
from thrax.ops.tests.watched_checks import WatchedChecks
from thrax.ops.yamcs_client import AlarmRecord, CommandRecord, origin_of
from thrax.postgres import sqlalchemy_url

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
MIRA = {"account": "11111111-1111-4111-8111-111111111111", "role": "operator"}
IVO = {"account": "22222222-2222-4222-8222-222222222222", "role": "operator"}
EVA = {"account": "33333333-3333-4333-8333-333333333333", "role": "instructor"}
BATTERY = {"processor": "realtime", "name": "/BALKAN2/BAT_SOC", "seq_num": 4}


def as_(who: dict[str, str]) -> dict[str, str]:
    """The headers the proxy sets for `who`."""
    return {"X-Thrax-Account": who["account"], "X-Thrax-Role": who["role"]}


@pytest.fixture
def yamcs() -> FakeYamcs:
    return FakeYamcs(lambda: NOW)


@pytest.fixture
def commands_checked(monkeypatch) -> WatchedChecks:
    """The checks for finished Commands, counted from before the service starts."""
    return WatchedChecks(monkeypatch, CommandWatcher, "check")


@pytest.fixture
def alarms_checked(monkeypatch) -> WatchedChecks:
    """The checks for alarms, counted from before the service starts."""
    return WatchedChecks(monkeypatch, AlarmWatcher, "check")


@pytest.fixture
def client(database_url, yamcs, commands_checked, alarms_checked):
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=yamcs,
        now=lambda: NOW,
        commands_every_s=0.02,
        alarms_every_s=0.02,
        scenario_services=FakeScenarioServices(),
        scenario_every_s=3600,
    )
    with TestClient(app) as opened:
        yield opened


def logged(client: TestClient, kind: str | None = None) -> list[tuple[str, dict | None]]:
    """The Logbook's lines, oldest first, each with who made it."""
    params = {"since": "2026-12-01T00:00:00Z"} | ({"kind": kind} if kind else {})
    return [(each["text"], each["by"]) for each in client.get("/logbook", params=params).json()]


def test_a_note_and_its_correction_each_keep_who_wrote_it(client):
    note = client.post("/logbook/notes", json={"text": "Dark"}, headers=as_(MIRA)).json()
    fix = {"text": "Not dark", "corrects": note["id"]}
    client.post("/logbook/notes", json=fix, headers=as_(IVO))

    assert note["by"] == MIRA
    assert logged(client) == [("Dark", MIRA), ("Not dark", IVO)]


def test_a_record_nobody_signed_in_made_has_no_one(client):
    client.post("/logbook/notes", json={"text": "Before accounts"})
    viewer = {**as_(MIRA), "X-Thrax-Role": "viewer"}
    client.post("/logbook/notes", json={"text": "A Viewer never gets here"}, headers=viewer)

    assert [by for _, by in logged(client)] == [None, None]


def test_each_step_of_a_run_keeps_who_did_it_and_the_run_who_began_and_ended_it(client):
    procedure = next(
        each
        for each in client.get("/procedures").json()
        if each["steps"] and each["steps"][0]["kind"] == "instruction"
    )
    run = client.post(f"/procedures/{procedure['id']}/runs", headers=as_(MIRA)).json()
    path = f"/runs/{run['id']}"
    client.post(f"{path}/steps/0/sign-off", json={}, headers=as_(IVO))
    client.post(f"{path}/steps/1/skip", json={"reason": "Done"}, headers=as_(MIRA))
    ended = client.post(f"{path}/abort", json={"reason": "Pass over"}, headers=as_(IVO)).json()

    assert [each["by"] for each in ended["step_records"][:3]] == [IVO, MIRA, None]
    assert (ended["by"], ended["ended_by"]) == (MIRA, IVO)
    assert [by for _, by in logged(client, "procedure")] == [MIRA, IVO]


def test_an_anomalys_history_keeps_who_made_each_change(client):
    opened = client.post("/anomalies", json={"title": "Frames lost"}, headers=as_(MIRA)).json()
    path = f"/anomalies/{opened['number']}/state"
    client.post(path, json={"state": "INVESTIGATING"}, headers=as_(IVO))
    closed = client.post(
        path, json={"state": "CLOSED", "resolution": "Rain"}, headers=as_(MIRA)
    ).json()

    assert [(each["state"], each["by"]) for each in closed["changes"]] == [
        ("OPEN", MIRA),
        ("INVESTIGATING", IVO),
        ("CLOSED", MIRA),
    ]
    assert [by for _, by in logged(client, "anomaly")] == [MIRA, IVO, MIRA]


def test_a_handover_keeps_who_signed_it_and_who_read_it_first(client):
    draft = {
        "covers_from": (NOW - timedelta(hours=8)).isoformat(),
        "covers_to": NOW.isoformat(),
        "report": REPORT,
        "summary": "Quiet",
    }
    signed = client.post("/handovers", json=draft, headers=as_(MIRA)).json()
    path = f"/handovers/{signed['id']}/read"
    client.post(path, headers=as_(IVO))
    again = client.post(path, headers=as_(MIRA)).json()

    assert (signed["by"], signed["read_by"]) == (MIRA, None)
    assert (again["by"], again["read_by"]) == (MIRA, IVO)
    assert logged(client, "handover") == [("Handover signed · Quiet", MIRA)]


def test_who_signed_a_handover_cant_be_changed(client, database_url):
    draft = {
        "covers_from": (NOW - timedelta(hours=8)).isoformat(),
        "covers_to": NOW.isoformat(),
        "report": REPORT,
        "summary": "Quiet",
    }
    client.post("/handovers", json=draft, headers=as_(MIRA))

    with psycopg.connect(database_url) as connection, pytest.raises(psycopg.errors.RaiseException):
        connection.execute("UPDATE handover SET by_account = %s", (IVO["account"],))


def sent(command_id: str, origin: str, outcome: str = "COMPLETED") -> CommandRecord:
    return CommandRecord.model_validate(
        {
            "id": command_id,
            "name": "PING",
            "arguments": [],
            "sent_at": NOW,
            "outcome": outcome,
            "message": None,
            "waiting_in_queue": False,
            "origin": origin,
        }
    )


def test_a_command_is_logged_with_who_queued_it_and_an_automatic_one_with_nobody(
    client, yamcs, commands_checked
):
    client.post("/commands", json={"name": "PING"}, headers=as_(MIRA))
    assert yamcs.issued_by == [MadeBy.model_validate(MIRA)]

    yamcs.commands = [
        sent("1", origin_of(MadeBy.model_validate(MIRA))),
        sent("2", "automatic-pass"),
        sent("3", "172.26.0.5"),
    ]
    commands_checked.wait_for_one()

    assert logged(client, "command") == [
        ("PING · COMPLETED", MIRA),
        ("PING · COMPLETED · Automatic Pass", None),
        ("PING · COMPLETED", None),
    ]


def test_a_command_taken_out_of_the_queue_is_logged_with_who_took_it_out(
    client, yamcs, commands_checked
):
    command_id = client.post("/commands", json={"name": "PING"}, headers=as_(MIRA)).json()["id"]
    client.delete(f"/commands/{command_id}", headers=as_(IVO))
    yamcs.commands = [sent(command_id, origin_of(MadeBy.model_validate(MIRA)), "REMOVED")]
    commands_checked.wait_for_one()

    assert logged(client, "command") == [("PING · REMOVED", IVO)]


def test_who_released_a_command_is_kept_and_a_refused_release_isnt(client):
    command_id = client.post("/commands", json={"name": "PING"}, headers=as_(MIRA)).json()["id"]
    client.post(f"/commands/{command_id}/release", headers=as_(IVO))
    assert client.post(f"/commands/{command_id}/release", headers=as_(MIRA)).status_code == 409

    [change] = client.get("/yamcs-changes").json()
    assert (change["action"], change["command_id"], change["by"]) == ("release", command_id, IVO)
    assert client.get("/yamcs-changes", params={"mission": "fleet"}).json() == [change]


def low_battery(acknowledged_at: datetime | None = None) -> AlarmRecord:
    return AlarmRecord(
        name="/BALKAN2/BAT_SOC",
        seq_num=4,
        level="ALARM",
        triggered_at=NOW - timedelta(minutes=5),
        label="BAT_SOC",
        value="18.2",
        dumped=False,
        acknowledged_at=acknowledged_at,
        comment=None,
    )


def test_an_alarm_is_raised_by_nobody_and_acknowledged_by_someone(client, yamcs, alarms_checked):
    client.post("/alarms/acknowledge", json=BATTERY, headers=as_(MIRA))
    yamcs.alarms = [low_battery(acknowledged_at=NOW)]
    alarms_checked.wait_for_one()

    assert logged(client, "alarm") == [
        ("ALARM raised · BAT_SOC 18.2", None),
        ("ALARM acknowledged · BAT_SOC", MIRA),
    ]


def test_a_shelve_and_its_end_are_logged_with_who_did_each(client, yamcs):
    yamcs.alarms = [low_battery()]
    shelve = {**BATTERY, "duration_ms": 2 * 3_600_000}
    client.post("/alarms/shelve", json=shelve, headers=as_(MIRA))
    client.post("/alarms/unshelve", json=BATTERY, headers=as_(IVO))
    yamcs.refuses = "Not shelved"
    client.post("/alarms/unshelve", json=BATTERY, headers=as_(IVO))

    entries = [each for each in logged(client, "alarm") if "shelved" in each[0]]
    assert entries == [
        ("ALARM shelved · BAT_SOC · for 2 h", MIRA),
        ("ALARM unshelved · BAT_SOC", IVO),
    ]


def test_a_scenario_run_its_actions_and_its_debrief_keep_who_did_each(client):
    started = client.post(
        "/scenario-runs", json={"scenario_id": "quiet-day"}, headers=as_(EVA)
    ).json()
    client.put("/scenario-runs/active/clock", json={"speed": 10, "paused": False}, headers=as_(EVA))
    client.post("/scenario-runs/active/end", headers=as_(EVA))
    answers = {"went_well": "Calm", "do_differently": "Sooner"}
    path = f"/debriefs/{started['id']}"
    client.post(f"{path}/sign", json=answers, headers=as_(MIRA))
    debrief = client.get(path).json()

    assert started["by"] == EVA
    assert debrief["reflection"]["by"] == MIRA
    assert [(each["text"], each["by"]) for each in debrief["timeline"]] == [
        ("Clock at 10 times", EVA),
        ("Run ended", EVA),
    ]


def test_a_station_choice_and_a_setting_keep_who_made_them(database_url):
    ops = fleet_records.Ops(database_url)
    flown = ops.fleet.spacecraft or []
    mira = MadeBy.model_validate(MIRA)
    ops.choices.made = [
        MadeChoice(
            station_id="svalbard",
            between=(fleet_records.BALKAN_2, fleet_records.BALKAN_1),
            overlap_start=fleet_records.NOW,
            chosen=fleet_records.BALKAN_1,
            chosen_at=fleet_records.NOW,
            by=mira,
        )
    ]
    ops.fleet.spacecraft = [
        each.model_copy(
            update={
                "priority": "HIGH",
                "priority_set_at": fleet_records.NOW,
                "priority_set_by": mira,
            }
        )
        for each in flown
        if each.norad_id == fleet_records.BALKAN_1
    ] + [each for each in flown if each.norad_id != fleet_records.BALKAN_1]

    def entries(client: TestClient) -> list[dict]:
        since = {"since": "2026-01-01T00:00:00Z", "mission": "fleet"}
        return client.get("/logbook", params=since).json()

    with TestClient(ops.app) as client:
        fleet_records._until(lambda: len(entries(client)) == 2)
        assert [each["by"] for each in entries(client)] == [MIRA, MIRA]


def test_an_approved_plan_says_who_approved_it(database_url):
    ops = fleet_records.Ops(database_url)
    ops.choices.predicted = [fleet_records._conflict_at_svalbard()]
    with TestClient(ops.app) as client:
        [conflict] = client.get("/pass-plan").json()["conflicts"]
        seen = {
            "conflict_id": conflict["id"],
            "overlap_start": conflict["overlap_start"],
            "spacecraft": conflict["gets_the_station"],
        }
        approval = {"decisions": [seen]}
        assert client.post("/pass-plan/approve", json=approval, headers=as_(MIRA)).is_success

        assert client.get("/pass-plan").json()["approved"]["by"] == MIRA
        assert logged(client) == [("Pass plan approved · 1 conflict, 0 by hand", MIRA)]


def test_records_from_before_stay_with_no_one_and_the_schema_goes_back(database_url):
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "migrations"))
    config.set_main_option("sqlalchemy.url", sqlalchemy_url(database_url))
    command.upgrade(config, "0020")
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO logbook_entry (at, kind, text, mission) VALUES (now(), 'note', 'Old', "
            "'live')"
        )
    command.upgrade(config, "head")
    with psycopg.connect(database_url) as connection:
        kept = connection.execute("SELECT text, by_account FROM logbook_entry").fetchall()
    assert kept == [("Old", None)]
    command.downgrade(config, "0020")
    command.upgrade(config, "head")
