"""The Operator's marks on an ESA week: kept by week, changed freely until the week's Reveal."""

from datetime import UTC, datetime

import psycopg
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations

NOW = datetime(2026, 11, 2, 18, tzinfo=UTC)
WEEK = "2000-03-06"


def ops(database_url: str) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=FakeYamcs(),
            now=lambda: NOW,
        )
    )


def mark(start: str = "2000-03-08T12:00:00Z", end: str = "2000-03-08T14:00:00Z", **rest) -> dict:
    return {"start": start, "end": end, **rest}


def test_a_mark_is_kept_with_its_interval_channel_and_note(database_url):
    with ops(database_url) as client:
        added = client.post(f"/replay-weeks/{WEEK}/marks", json=mark(channel=12, note="Spike"))
        week = client.get(f"/replay-weeks/{WEEK}").json()

    assert added.status_code == 201
    assert week == {
        "week_start": WEEK,
        "revealed_at": None,
        "marks": [
            {
                "id": added.json()["id"],
                "start": "2000-03-08T12:00:00Z",
                "end": "2000-03-08T14:00:00Z",
                "channel": 12,
                "note": "Spike",
                "created_at": "2026-11-02T18:00:00Z",
                "edited_at": None,
            }
        ],
    }


def test_a_mark_with_no_channel_is_on_any_channel(database_url):
    with ops(database_url) as client:
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark())
        [kept] = client.get(f"/replay-weeks/{WEEK}").json()["marks"]

    assert (kept["channel"], kept["note"]) == (None, "")


def test_marks_can_be_edited_and_removed(database_url):
    with ops(database_url) as client:
        first = client.post(f"/replay-weeks/{WEEK}/marks", json=mark()).json()
        second = client.post(
            f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-10T00:00:00Z", "2000-03-10T01:00:00Z")
        ).json()

        edited = client.put(
            f"/replay-weeks/{WEEK}/marks/{first['id']}", json=mark(channel=3, note="Drift")
        )
        removed = client.delete(f"/replay-weeks/{WEEK}/marks/{second['id']}")
        marks = client.get(f"/replay-weeks/{WEEK}").json()["marks"]

    assert (edited.status_code, removed.status_code) == (200, 204)
    assert [(each["id"], each["channel"], each["note"], each["edited_at"]) for each in marks] == [
        (first["id"], 3, "Drift", "2026-11-02T18:00:00Z")
    ]


def test_a_mark_must_lie_inside_its_week_and_have_a_length(database_url):
    with ops(database_url) as client:
        before = client.post(f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-05T23:00:00Z"))
        after = client.post(
            f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-12T23:00:00Z", "2000-03-13T00:00:01Z")
        )
        backwards = client.post(
            f"/replay-weeks/{WEEK}/marks", json=mark("2000-03-08T14:00:00Z", "2000-03-08T12:00:00Z")
        )
        not_a_monday = client.post("/replay-weeks/2000-03-07/marks", json=mark())
        no_channel_101 = client.post(f"/replay-weeks/{WEEK}/marks", json=mark(channel=101))

    assert [
        each.status_code for each in (before, after, backwards, not_a_monday, no_channel_101)
    ] == [422, 422, 422, 422, 422]


def test_a_missing_mark_is_a_404(database_url):
    with ops(database_url) as client:
        assert client.put(f"/replay-weeks/{WEEK}/marks/999", json=mark()).status_code == 404
        assert client.delete(f"/replay-weeks/{WEEK}/marks/999").status_code == 404


def test_a_revealed_weeks_marks_cant_change(database_url):
    with ops(database_url) as client:
        kept = client.post(f"/replay-weeks/{WEEK}/marks", json=mark()).json()
        with psycopg.connect(database_url, autocommit=True) as connection:
            connection.execute(
                "UPDATE replay_week SET revealed_at = %s WHERE week_start = %s", (NOW, WEEK)
            )

        assert client.post(f"/replay-weeks/{WEEK}/marks", json=mark()).status_code == 409
        assert (
            client.put(f"/replay-weeks/{WEEK}/marks/{kept['id']}", json=mark()).status_code == 409
        )
        assert client.delete(f"/replay-weeks/{WEEK}/marks/{kept['id']}").status_code == 409


def test_the_weeks_list_counts_each_weeks_marks(database_url):
    with ops(database_url) as client:
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark())
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark(note="Again"))
        client.post(
            "/replay-weeks/2000-01-03/marks",
            json=mark("2000-01-04T00:00:00Z", "2000-01-04T01:00:00Z"),
        )

        weeks = client.get("/replay-weeks").json()

    assert [(each["week_start"], each["marks"], each["revealed_at"]) for each in weeks] == [
        ("2000-01-03", 1, None),
        (WEEK, 2, None),
    ]


def test_marks_belong_to_no_mission_and_never_reach_the_logbook(database_url):
    with ops(database_url) as client:
        client.post(f"/replay-weeks/{WEEK}/marks", json=mark(note="Spike"))
        logbook = client.get("/logbook", params={"day": "2026-11-02"}).json()

    assert all("Spike" not in str(entry) for entry in logbook)
