"""The Logbook's mode entries, from the Mode's and the ADCS mode's value ranges in Yamcs."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.mode_entries import ModeWatcher
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations
from thrax.ops.tests.recorded_ranges import ADCS_MODE_RANGES
from thrax.ops.tests.watched_checks import WatchedChecks
from thrax.ops.yamcs_client import ValueRange, value_range

NOW = datetime(2026, 10, 30, 13, 0, tzinfo=UTC)


def ops(database_url: str, yamcs: FakeYamcs) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs,
            now=lambda: NOW,
            modes_every_s=0.01,
        )
    )


@pytest.fixture
def checks(monkeypatch: pytest.MonkeyPatch) -> WatchedChecks:
    return WatchedChecks(monkeypatch, ModeWatcher, "check")


@pytest.fixture
def logged(checks: WatchedChecks) -> Callable[[TestClient], list[tuple[str, str]]]:
    """Read the day's mode entries, once a new check for them has ended."""

    def read(client: TestClient) -> list[tuple[str, str]]:
        checks.wait_for_one()
        entries = client.get("/logbook", params={"day": "2026-10-30", "kind": "mode"}).json()
        return [(entry["at"], entry["text"]) for entry in entries]

    return read


def mode(at: str, value: str, samples: int = 60) -> ValueRange:
    return ValueRange(start=datetime.fromisoformat(at), value=value, samples=samples)


def test_a_range_is_read_with_its_start_value_and_samples():
    first = value_range(ADCS_MODE_RANGES["range"][-1])

    assert first == ValueRange(
        start=datetime(2026, 10, 30, 9, 13, 0, 85000, tzinfo=UTC),
        value="SUN",
        samples=first.samples,
    )
    assert first.samples == 420


def test_the_live_mission_s_morning_gives_two_adcs_changes_and_no_decoding_junk(
    database_url, logged
):
    yamcs = FakeYamcs()
    yamcs.ranges = {"ADCS_MODE": [value_range(entry) for entry in ADCS_MODE_RANGES["range"]]}

    with ops(database_url, yamcs) as client:
        entries = logged(client)

    assert entries == [
        ("2026-10-30T09:13:00.085000Z", "ADCS mode DETUMBLE → SUN"),
        ("2026-10-30T08:43:00.064000Z", "ADCS mode SUN → DETUMBLE"),
    ]


def test_each_mode_change_is_one_entry_at_its_time_and_the_first_range_is_none(
    database_url, logged
):
    yamcs = FakeYamcs()
    yamcs.ranges = {
        "OBC_MODE": [
            mode("2026-10-30T03:00:00Z", "NOMINAL"),
            mode("2026-10-30T03:12:00Z", "SAFE"),
            mode("2026-10-30T09:30:05Z", "NOMINAL"),
        ]
    }

    with ops(database_url, yamcs) as client:
        entries = logged(client)

    assert entries == [
        ("2026-10-30T09:30:05Z", "Mode SAFE → NOMINAL"),
        ("2026-10-30T03:12:00Z", "Mode NOMINAL → SAFE"),
    ]


def test_the_same_mode_either_side_of_a_gap_is_no_change(database_url, logged):
    yamcs = FakeYamcs()
    yamcs.ranges = {
        "OBC_MODE": [
            mode("2026-10-30T03:00:00Z", "NOMINAL"),
            mode("2026-10-30T05:00:00Z", "NOMINAL"),
        ]
    }

    with ops(database_url, yamcs) as client:
        assert logged(client) == []


def test_a_change_a_dump_brings_down_later_is_logged_at_its_own_time(database_url, logged):
    yamcs = FakeYamcs()
    yamcs.ranges = {
        "OBC_MODE": [mode("2026-10-30T03:00:00Z", "NOMINAL"), mode("2026-10-30T09:30:00Z", "SAFE")]
    }

    with ops(database_url, yamcs) as client:
        live = logged(client)
        # The Dump fills the gap: safe mode began at 04:41, out of contact.
        yamcs.ranges = {
            "OBC_MODE": [
                mode("2026-10-30T03:00:00Z", "NOMINAL"),
                mode("2026-10-30T04:41:00Z", "SAFE"),
            ]
        }
        dumped = logged(client)

    assert live == [("2026-10-30T09:30:00Z", "Mode NOMINAL → SAFE")]
    assert ("2026-10-30T04:41:00Z", "Mode NOMINAL → SAFE") in dumped


def test_checking_again_or_restarting_writes_nothing_new(database_url, logged):
    yamcs = FakeYamcs()
    yamcs.ranges = {
        "ADCS_MODE": [mode("2026-10-30T08:00:00Z", "DETUMBLE"), mode("2026-10-30T08:20:00Z", "SUN")]
    }

    with ops(database_url, yamcs) as client:
        first = logged(client)
    with ops(database_url, yamcs) as client:
        again = logged(client)

    assert first == [("2026-10-30T08:20:00Z", "ADCS mode DETUMBLE → SUN")]
    assert again == first


def test_ranges_older_than_7_days_are_not_read(database_url, checks):
    yamcs = FakeYamcs()
    old = NOW - timedelta(days=8)
    yamcs.ranges = {
        "OBC_MODE": [
            ValueRange(start=old, value="NOMINAL", samples=10),
            ValueRange(start=old + timedelta(hours=1), value="SAFE", samples=10),
        ]
    }

    with ops(database_url, yamcs) as client:
        checks.wait_for_one()
        entries = client.get("/logbook", params={"limit": 10}).json()

    assert entries == []
