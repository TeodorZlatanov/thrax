"""The Operator's notes: saved with their time, never changed, put right by a correction."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.database import upgrade_schema
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations

NOW = datetime(2026, 10, 30, 14, 2, 11, tzinfo=UTC)


class Clock:
    """A clock a test moves by hand."""

    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def ops(database_url: str, clock: Clock | None = None) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(),
            now=clock or Clock(NOW),
        )
    )


def test_a_note_is_saved_with_its_time_and_listed_on_its_day(database_url):
    with ops(database_url) as client:
        saved = client.post("/logbook/notes", json={"text": "Battery low after eclipse"})
        today = client.get("/logbook", params={"day": "2026-10-30"}).json()
        yesterday = client.get("/logbook", params={"day": "2026-10-29"}).json()

    assert saved.status_code == 201
    assert saved.json() == {
        "id": saved.json()["id"],
        "at": "2026-10-30T14:02:11Z",
        "kind": "note",
        "text": "Battery low after eclipse",
        "subject_kind": None,
        "subject_id": None,
        "corrects_entry_id": None,
        "mission": "live",
        "by": None,
    }
    assert today == [saved.json()]
    assert yesterday == []


def test_entries_come_newest_first_and_the_newest_can_be_asked_for(database_url):
    clock = Clock(NOW)
    with ops(database_url, clock) as client:
        for minutes, text in [(0, "first"), (5, "second"), (10, "third")]:
            clock.at = NOW + timedelta(minutes=minutes)
            client.post("/logbook/notes", json={"text": text})
        day = client.get("/logbook", params={"day": "2026-10-30"}).json()
        newest = client.get("/logbook", params={"limit": 2}).json()
        too_many = client.get("/logbook", params={"limit": 51})
        neither = client.get("/logbook")

    assert [entry["text"] for entry in day] == ["third", "second", "first"]
    assert [entry["text"] for entry in newest] == ["third", "second"]
    assert too_many.status_code == 422
    assert neither.status_code == 422


def test_a_note_can_be_filtered_by_kind(database_url):
    with ops(database_url) as client:
        client.post("/logbook/notes", json={"text": "a note"})
        notes = client.get("/logbook", params={"day": "2026-10-30", "kind": "note"}).json()
        passes = client.get("/logbook", params={"day": "2026-10-30", "kind": "pass"}).json()
        unknown = client.get("/logbook", params={"day": "2026-10-30", "kind": "gossip"})

    assert len(notes) == 1
    assert passes == []
    assert unknown.status_code == 422


def test_a_correction_refers_to_the_note_it_puts_right(database_url):
    with ops(database_url) as client:
        wrong = client.post("/logbook/notes", json={"text": "Sent TX OFF"}).json()
        fixed = client.post(
            "/logbook/notes",
            json={"text": "Correction: it was TX ON", "corrects": wrong["id"]},
        ).json()
        day = client.get("/logbook", params={"day": "2026-10-30"}).json()

    assert fixed["corrects_entry_id"] == wrong["id"]
    assert {entry["text"] for entry in day} == {"Sent TX OFF", "Correction: it was TX ON"}


def test_an_empty_note_or_a_correction_of_nothing_is_refused(database_url):
    with ops(database_url) as client:
        empty = client.post("/logbook/notes", json={"text": ""})
        of_nothing = client.post("/logbook/notes", json={"text": "fix", "corrects": 999})

    assert empty.status_code == 422
    assert of_nothing.status_code == 422


def test_the_database_refuses_to_change_or_delete_an_entry(database_url):
    with ops(database_url) as client:
        client.post("/logbook/notes", json={"text": "written once"})

    refused = pytest.raises(psycopg.errors.RaiseException, match="never changed or deleted")
    with psycopg.connect(database_url) as connection, refused:
        connection.execute("UPDATE logbook_entry SET text = 'rewritten'")
    refused = pytest.raises(psycopg.errors.RaiseException, match="never changed or deleted")
    with psycopg.connect(database_url) as connection, refused:
        connection.execute("DELETE FROM logbook_entry")


def test_the_schema_upgrades_an_empty_database_and_leaves_an_upgraded_one_alone(database_url):
    upgrade_schema(database_url)
    with psycopg.connect(database_url) as connection:
        connection.execute(
            "INSERT INTO logbook_entry (at, kind, text) VALUES (now(), 'note', 'kept')"
        )

    upgrade_schema(database_url)

    with psycopg.connect(database_url) as connection:
        version = connection.execute("SELECT version_num FROM alembic_version").fetchone()
        count = connection.execute("SELECT count(*) FROM logbook_entry").fetchone()
    assert version == ("0021",)
    assert count == (1,)


def test_entries_survive_a_restart_of_the_service(database_url):
    with ops(database_url) as client:
        client.post("/logbook/notes", json={"text": "before the restart"})

    with ops(database_url) as client:
        day = client.get("/logbook", params={"day": "2026-10-30"}).json()

    assert [entry["text"] for entry in day] == ["before the restart"]
