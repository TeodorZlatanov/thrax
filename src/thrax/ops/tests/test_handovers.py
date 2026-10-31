"""Handovers: each follows on from the last, is kept as signed, and is marked read once."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations

MORNING = datetime(2026, 10, 31, 7, 58, 0, tzinfo=UTC)

REPORT = {
    "passes": [
        {
            "station": "PLANA",
            "aos": "2026-10-31T03:10:00Z",
            "los": "2026-10-31T03:19:00Z",
            "frames_received": 642,
            "frames_lost": 3,
            "best_link_margin_db": 17.1,
            "cut": False,
        }
    ],
    "open_alarms": [
        {
            "level": "WARN",
            "subject": "Command failed: TX_OFF · TIMED OUT",
            "raised_at": "2026-10-30T14:15:49Z",
            "state": "UNACKNOWLEDGED",
        }
    ],
    "open_anomalies": [{"number": 2, "title": "Frames lost at Plana", "state": "OPEN"}],
    "commands_sent": [
        {
            "command": "DUMP",
            "arguments": "from=2026-10-31 06:54:00 to=2026-10-31 08:54:00",
            "sent_at": "2026-10-31T08:54:19Z",
            "stage": "COMPLETED",
        }
    ],
    "commands_queued": [{"command": "PING", "arguments": ""}],
    "schedule": [{"runs_at": "2026-10-31T18:00:00Z", "command": "TX_OFF", "arguments": ""}],
    "notes": [{"at": "2026-10-31T03:20:00Z", "text": "Plana lost three Frames at LOS"}],
}


class Clock:
    """A clock a test moves by hand."""

    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def ops(database_url: str, clock: Clock) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(clock),
            now=clock,
        )
    )


def sign(client: TestClient, covers_from: str, covers_to: str, summary: str = "Quiet night"):
    return client.post(
        "/handovers",
        json={
            "covers_from": covers_from,
            "covers_to": covers_to,
            "report": REPORT,
            "summary": summary,
        },
    )


def test_the_first_draft_covers_the_last_24_hours(database_url):
    with ops(database_url, Clock(MORNING)) as client:
        start = client.get("/handovers/draft-start").json()

    assert start == {"covers_from": "2026-10-30T07:58:00Z"}


def test_a_signed_handover_is_kept_as_signed_and_logged(database_url):
    with ops(database_url, Clock(MORNING)) as client:
        signed = sign(
            client,
            "2026-10-30T07:58:00Z",
            "2026-10-31T07:57:00Z",
            "  Quiet night; PLANA lost three Frames.\nAN-0002 is open. ",
        )
        read = client.get(f"/handovers/{signed.json()['id']}").json()
        entries = client.get("/logbook", params={"day": "2026-10-31", "kind": "handover"}).json()

    assert signed.status_code == 201
    handover = signed.json()
    assert handover["summary"] == "Quiet night; PLANA lost three Frames.\nAN-0002 is open."
    assert (handover["signed_at"], handover["read_at"]) == ("2026-10-31T07:58:00Z", None)
    assert handover["report"]["passes"][0]["frames_received"] == 642
    assert read == handover
    assert [(entry["text"], entry["subject_id"]) for entry in entries] == [
        ("Handover signed · Quiet night; PLANA lost three Frames.", str(handover["id"]))
    ]


def test_the_next_draft_starts_where_the_last_handover_ended(database_url):
    clock = Clock(MORNING)
    with ops(database_url, clock) as client:
        sign(client, "2026-10-30T07:58:00Z", "2026-10-31T07:57:00Z")
        clock.at += timedelta(hours=12)
        start = client.get("/handovers/draft-start").json()
        overlapping = sign(client, "2026-10-30T07:58:00Z", "2026-10-31T19:50:00Z")
        following = sign(client, "2026-10-31T07:57:00Z", "2026-10-31T19:50:00Z")

    assert start == {"covers_from": "2026-10-31T07:57:00Z"}
    assert overlapping.status_code == 409
    assert following.status_code == 201


@pytest.mark.parametrize(
    "change",
    [
        {"summary": "   "},
        {"report": {**REPORT, "passes": [{"station": "PLANA"}]}},
        {"report": {**REPORT, "extra": []}},
        {"covers_to": "2026-10-30T07:00:00Z"},
    ],
)
def test_an_empty_summary_a_bad_report_or_a_backwards_range_is_refused(database_url, change):
    body = {
        "covers_from": "2026-10-30T07:58:00Z",
        "covers_to": "2026-10-31T07:57:00Z",
        "report": REPORT,
        "summary": "Quiet night",
        **change,
    }
    with ops(database_url, Clock(MORNING)) as client:
        answer = client.post("/handovers", json=body)
        listed = client.get("/handovers").json()

    assert answer.status_code == 422
    assert listed == []


def test_the_newest_handover_is_unread_until_marked_read_once(database_url):
    clock = Clock(MORNING)
    with ops(database_url, clock) as client:
        handover_id = sign(client, "2026-10-30T07:58:00Z", "2026-10-31T07:57:00Z").json()["id"]
        unread = client.get("/handovers/unread").json()
        clock.at += timedelta(hours=1)
        marked = client.post(f"/handovers/{handover_id}/read").json()
        clock.at += timedelta(hours=1)
        again = client.post(f"/handovers/{handover_id}/read").json()
        after = client.get("/handovers/unread").json()
        missing = client.post("/handovers/99/read")

    assert unread["id"] == handover_id
    assert marked["read_at"] == "2026-10-31T08:58:00Z"
    assert again["read_at"] == "2026-10-31T08:58:00Z"
    assert after is None
    assert missing.status_code == 404


def test_the_database_refuses_to_change_a_signed_handover(database_url):
    with ops(database_url, Clock(MORNING)) as client:
        sign(client, "2026-10-30T07:58:00Z", "2026-10-31T07:57:00Z")

    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never changed"),
    ):
        connection.execute("UPDATE handover SET summary = 'Rewritten'")


def test_the_notes_since_a_time_come_oldest_first_across_days(database_url):
    clock = Clock(datetime(2026, 10, 30, 23, 50, tzinfo=UTC))
    with ops(database_url, clock) as client:
        client.post("/logbook/notes", json={"text": "Before midnight"})
        clock.at += timedelta(minutes=20)
        client.post("/logbook/notes", json={"text": "After midnight"})
        notes = client.get(
            "/logbook", params={"since": "2026-10-30T23:00:00Z", "kind": "note"}
        ).json()
        later = client.get("/logbook", params={"since": "2026-10-31T00:00:00Z"}).json()

    assert [note["text"] for note in notes] == ["Before midnight", "After midnight"]
    assert [entry["text"] for entry in later] == ["After midnight"]
