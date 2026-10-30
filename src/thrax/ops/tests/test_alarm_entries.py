"""The Logbook's alarm entries, from Yamcs's alarm archive: each alarm raised and acknowledged."""

import copy
import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations
from thrax.ops.tests.recorded_alarms import (
    DUMPED_LOW_CHARGE_ACKNOWLEDGED,
    LOW_CHARGE_ACKNOWLEDGED_WITH_A_COMMENT,
    SAFE_MODE_WAITING,
    STATIONS_OFFLINE_ACKNOWLEDGED,
)
from thrax.ops.yamcs_client import alarm_record

# The recorded alarms were raised by test samples timed in 2021, and acknowledged in 2026.
NOW = datetime(2021, 11, 2, 6, 0, tzinfo=UTC)
RAISED_DAY = "2021-11-02"
ACKNOWLEDGED_DAY = "2026-10-30"


def received_live(entry: dict) -> dict:
    """`entry` as the Live Mission would archive it: a live sample reaches Yamcs within a second.

    The recorded test samples were timed in 2021 and received in 2026, which reads as a Dump.
    """
    changed = copy.deepcopy(entry)
    trigger = changed["parameterDetail"]["triggerValue"]
    generated = datetime.fromisoformat(trigger["generationTime"])
    trigger["acquisitionTime"] = (generated + timedelta(milliseconds=400)).isoformat()
    return changed


def ops(database_url: str, yamcs: FakeYamcs) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs,
            now=lambda: NOW,
            alarms_every_s=0.01,
        )
    )


def logged(client: TestClient, day: str) -> list[tuple[str, str]]:
    time.sleep(0.2)
    entries = client.get("/logbook", params={"day": day, "kind": "alarm"}).json()
    return [(entry["at"], entry["text"]) for entry in entries]


def test_each_alarm_raised_is_logged_at_the_time_of_its_sample(database_url):
    yamcs = FakeYamcs()
    yamcs.alarms = [
        alarm_record(DUMPED_LOW_CHARGE_ACKNOWLEDGED),
        alarm_record(received_live(SAFE_MODE_WAITING)),
    ]

    with ops(database_url, yamcs) as client:
        assert logged(client, RAISED_DAY) == [
            ("2021-11-02T04:34:43.001000Z", "ALARM raised · OBC_MODE SAFE"),
            ("2021-11-02T01:30:27.001000Z", "WARN raised · BAT_SOC 30 · in a Dump"),
        ]


def test_each_acknowledgement_is_logged_with_its_comment(database_url):
    yamcs = FakeYamcs()
    yamcs.alarms = [
        alarm_record(DUMPED_LOW_CHARGE_ACKNOWLEDGED),
        alarm_record(received_live(LOW_CHARGE_ACKNOWLEDGED_WITH_A_COMMENT)),
        alarm_record(received_live(SAFE_MODE_WAITING)),
    ]

    with ops(database_url, yamcs) as client:
        assert logged(client, ACKNOWLEDGED_DAY) == [
            (
                "2026-10-30T13:54:24.042000Z",
                "WARN acknowledged · BAT_SOC · Seen; battery warming up",
            ),
            ("2026-10-30T13:54:24.008000Z", "WARN acknowledged · BAT_SOC"),
        ]


def test_an_acknowledgement_made_after_a_check_is_logged_by_the_next(database_url):
    waiting = alarm_record(received_live(LOW_CHARGE_ACKNOWLEDGED_WITH_A_COMMENT)).model_copy(
        update={"acknowledged_at": None, "comment": None}
    )
    yamcs = FakeYamcs()
    yamcs.alarms = [waiting]

    with ops(database_url, yamcs) as client:
        assert logged(client, ACKNOWLEDGED_DAY) == []
        yamcs.alarms = [alarm_record(received_live(LOW_CHARGE_ACKNOWLEDGED_WITH_A_COMMENT))]
        assert len(logged(client, ACKNOWLEDGED_DAY)) == 1
        assert len(logged(client, RAISED_DAY)) == 1


def test_repeated_checks_and_a_restart_never_log_an_alarm_twice(database_url):
    yamcs = FakeYamcs()
    yamcs.alarms = [alarm_record(received_live(LOW_CHARGE_ACKNOWLEDGED_WITH_A_COMMENT))]

    with ops(database_url, yamcs) as client:
        first = logged(client, RAISED_DAY) + logged(client, ACKNOWLEDGED_DAY)
    with ops(database_url, yamcs) as client:
        again = logged(client, RAISED_DAY) + logged(client, ACKNOWLEDGED_DAY)

    assert len(first) == 2
    assert again == first


def test_nothing_is_logged_while_yamcs_cant_be_read(database_url):
    yamcs = FakeYamcs()
    yamcs.alarms = None

    with ops(database_url, yamcs) as client:
        assert logged(client, RAISED_DAY) == []


def test_an_alarm_entry_names_its_alarm(database_url):
    yamcs = FakeYamcs()
    yamcs.alarms = [alarm_record(received_live(SAFE_MODE_WAITING))]

    with ops(database_url, yamcs) as client:
        time.sleep(0.2)
        [entry] = client.get("/logbook", params={"day": RAISED_DAY}).json()

    assert entry["kind"] == "alarm"
    assert entry["subject_kind"] == "alarm"
    assert entry["subject_id"] == "/BALKAN2/OBC_MODE:2021-11-02T04:34:43.001000+00:00:8"


def test_an_ops_event_alarm_is_logged_by_its_message(database_url):
    yamcs = FakeYamcs()
    yamcs.alarms = [alarm_record(STATIONS_OFFLINE_ACKNOWLEDGED)]

    with ops(database_url, yamcs) as client:
        assert logged(client, ACKNOWLEDGED_DAY) == [
            (
                "2026-10-30T14:17:49.623000Z",
                "ALARM acknowledged · Ground stations Offline: the Ground Station Emulator "
                "isn't responding · Stations restarted by hand",
            ),
            (
                "2026-10-30T14:17:47.580000Z",
                "ALARM raised · Ground stations Offline: the Ground Station Emulator "
                "isn't responding",
            ),
        ]
