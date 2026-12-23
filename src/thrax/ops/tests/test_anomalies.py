"""Anomalies: numbered, moved through their states by the rules, logged, and never deleted."""

from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations

START = datetime(2026, 10, 31, 9, 0, 0, tzinfo=UTC)


class Clock:
    """A clock a test moves by hand."""

    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def advance(self, seconds: float) -> None:
        self.at += timedelta(seconds=seconds)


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


def anomaly_entries(client: TestClient) -> list[tuple[str, str, str]]:
    entries = client.get("/logbook", params={"day": "2026-10-31", "kind": "anomaly"}).json()
    return [(entry["at"], entry["text"], entry["subject_id"]) for entry in reversed(entries)]


def test_an_anomaly_opens_numbered_and_open_and_the_logbook_records_it(database_url):
    with ops(database_url, Clock(START)) as client:
        first = client.post("/anomalies", json={"title": "  Battery cold after HEATER OFF "})
        second = client.post(
            "/anomalies", json={"title": "Frames lost at Plana", "description": " Six lost. "}
        )
        entries = anomaly_entries(client)

    assert first.status_code == 201
    anomaly = first.json()
    assert (anomaly["number"], anomaly["title"], anomaly["state"], anomaly["description"]) == (
        1,
        "Battery cold after HEATER OFF",
        "OPEN",
        "",
    )
    assert anomaly["changes"] == [
        {"at": "2026-10-31T09:00:00Z", "state": "OPEN", "resolution": None, "by": None}
    ]
    assert (second.json()["number"], second.json()["description"]) == (2, "Six lost.")
    assert entries == [
        ("2026-10-31T09:00:00Z", "AN-0001 opened · Battery cold after HEATER OFF", "1"),
        ("2026-10-31T09:00:00Z", "AN-0002 opened · Frames lost at Plana", "2"),
    ]


def test_an_anomaly_is_investigated_closed_with_a_resolution_and_reopened(database_url):
    clock = Clock(START)
    with ops(database_url, clock) as client:
        client.post("/anomalies", json={"title": "Battery cold"})
        clock.advance(60)
        client.post("/anomalies/1/state", json={"state": "INVESTIGATING"})
        clock.advance(60)
        closed = client.post(
            "/anomalies/1/state", json={"state": "CLOSED", "resolution": "Heater left OFF"}
        ).json()
        clock.advance(60)
        reopened = client.post("/anomalies/1/state", json={"state": "OPEN"}).json()
        entries = anomaly_entries(client)

    assert (closed["state"], closed["resolution"]) == ("CLOSED", "Heater left OFF")
    assert (reopened["state"], reopened["resolution"], reopened["changed_at"]) == (
        "OPEN",
        None,
        "2026-10-31T09:03:00Z",
    )
    assert [(change["state"], change["resolution"]) for change in reopened["changes"]] == [
        ("OPEN", None),
        ("INVESTIGATING", None),
        ("CLOSED", "Heater left OFF"),
        ("OPEN", None),
    ]
    assert [text for _, text, _ in entries] == [
        "AN-0001 opened · Battery cold",
        "AN-0001 INVESTIGATING",
        "AN-0001 CLOSED · Heater left OFF",
        "AN-0001 reopened",
    ]


def test_an_open_anomaly_can_be_closed_straight_away(database_url):
    with ops(database_url, Clock(START)) as client:
        client.post("/anomalies", json={"title": "A false alarm"})
        closed = client.post(
            "/anomalies/1/state", json={"state": "CLOSED", "resolution": "Not a fault"}
        )

    assert closed.json()["state"] == "CLOSED"


@pytest.mark.parametrize(
    ("states", "refused"),
    [
        (["INVESTIGATING"], "OPEN"),
        ([], "OPEN"),
        (["INVESTIGATING"], "INVESTIGATING"),
        (["CLOSED"], "INVESTIGATING"),
        (["CLOSED"], "CLOSED"),
    ],
)
def test_a_change_the_rules_dont_allow_is_refused(database_url, states, refused):
    with ops(database_url, Clock(START)) as client:
        client.post("/anomalies", json={"title": "Battery cold"})
        for state in states:
            client.post("/anomalies/1/state", json={"state": state, "resolution": "Fixed"})
        answer = client.post("/anomalies/1/state", json={"state": refused, "resolution": "Again"})
        anomaly = client.get("/anomalies/1").json()

    assert answer.status_code == 409
    assert len(anomaly["changes"]) == 1 + len(states)


def test_closing_needs_a_resolution(database_url):
    with ops(database_url, Clock(START)) as client:
        client.post("/anomalies", json={"title": "Battery cold"})
        missing = client.post("/anomalies/1/state", json={"state": "CLOSED"})
        blank = client.post("/anomalies/1/state", json={"state": "CLOSED", "resolution": "  "})
        anomaly = client.get("/anomalies/1").json()

    assert (missing.status_code, missing.json()["detail"]) == (422, "Closing needs a resolution")
    assert blank.status_code == 422
    assert anomaly["state"] == "OPEN"


def test_the_title_and_description_can_be_edited_until_it_is_closed(database_url):
    with ops(database_url, Clock(START)) as client:
        client.post("/anomalies", json={"title": "Battery cold"})
        edited = client.patch(
            "/anomalies/1", json={"description": "Fell to -2 °C over Svalbard"}
        ).json()
        client.post("/anomalies/1/state", json={"state": "CLOSED", "resolution": "Heater on"})
        refused = client.patch("/anomalies/1", json={"title": "Battery very cold"})
        entries = anomaly_entries(client)

    assert (edited["title"], edited["description"]) == (
        "Battery cold",
        "Fell to -2 °C over Svalbard",
    )
    assert refused.status_code == 409
    assert len(entries) == 2


def test_the_list_puts_open_and_investigating_first_then_closed(database_url):
    clock = Clock(START)
    with ops(database_url, clock) as client:
        for title in ("First", "Second", "Third"):
            client.post("/anomalies", json={"title": title})
            clock.advance(60)
        client.post("/anomalies/1/state", json={"state": "CLOSED", "resolution": "Done"})
        clock.advance(60)
        client.post("/anomalies/2/state", json={"state": "INVESTIGATING"})
        listed = client.get("/anomalies").json()
        missing = client.get("/anomalies/9")

    assert [(each["number"], each["state"]) for each in listed] == [
        (2, "INVESTIGATING"),
        (3, "OPEN"),
        (1, "CLOSED"),
    ]
    assert missing.status_code == 404


def test_views_and_links_are_added_and_a_repeated_link_changes_nothing(database_url):
    with ops(database_url, Clock(START)) as client:
        client.post("/anomalies", json={"title": "Battery cold"})
        view = {
            "parameter": "BAT_T",
            "start": "2026-10-31T03:10:00Z",
            "end": "2026-10-31T04:10:00Z",
        }
        client.post("/anomalies/1/views", json=view)
        link = {"kind": "run", "target": "4", "label": "Safe mode recovery v1 · COMPLETED"}
        client.post("/anomalies/1/links", json=link)
        anomaly = client.post("/anomalies/1/links", json=link).json()

    assert [(each["parameter"], each["start"], each["end"]) for each in anomaly["views"]] == [
        ("BAT_T", "2026-10-31T03:10:00Z", "2026-10-31T04:10:00Z")
    ]
    assert [(each["kind"], each["target"], each["label"]) for each in anomaly["links"]] == [
        ("run", "4", "Safe mode recovery v1 · COMPLETED")
    ]


@pytest.mark.parametrize(
    ("view", "problem"),
    [
        (
            {"parameter": "BAT_T", "start": "2026-10-31T04:10:00Z", "end": "2026-10-31T03:10:00Z"},
            "End must be after the start",
        ),
        (
            {"parameter": "BAT_X", "start": "2026-10-31T03:10:00Z", "end": "2026-10-31T04:10:00Z"},
            "BAT_X isn't a Telemetry parameter",
        ),
    ],
)
def test_a_view_that_ends_before_it_starts_or_names_no_parameter_is_refused(
    database_url, view, problem
):
    with ops(database_url, Clock(START)) as client:
        client.post("/anomalies", json={"title": "Battery cold"})
        answer = client.post("/anomalies/1/views", json=view)
        opened = client.post("/anomalies", json={"title": "Again", "views": [view]})

    assert (answer.status_code, answer.json()["detail"]) == (422, problem)
    assert opened.status_code == 422


def test_an_anomaly_can_open_with_its_first_link_and_view(database_url):
    with ops(database_url, Clock(START)) as client:
        anomaly = client.post(
            "/anomalies",
            json={
                "title": "BAT_SOC below 20%",
                "links": [
                    {"kind": "alarm", "target": "/BALKAN2/BAT_SOC:1", "label": "ALARM · BAT_SOC"}
                ],
                "views": [
                    {
                        "parameter": "BAT_SOC",
                        "start": "2026-10-31T08:30:00Z",
                        "end": "2026-10-31T09:30:00Z",
                    }
                ],
            },
        ).json()

    assert [each["kind"] for each in anomaly["links"]] == ["alarm"]
    assert [each["parameter"] for each in anomaly["views"]] == ["BAT_SOC"]


def test_the_database_refuses_to_delete_an_anomaly(database_url):
    with ops(database_url, Clock(START)) as client:
        client.post("/anomalies", json={"title": "Battery cold"})

    with (
        psycopg.connect(database_url) as connection,
        pytest.raises(psycopg.errors.RaiseException, match="never deleted"),
    ):
        connection.execute("DELETE FROM anomaly_change")
