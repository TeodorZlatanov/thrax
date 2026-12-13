"""What a Scenario run needs from Yamcs's simulation time, checked on the real Yamcs.

Run with `./manage.py test-yamcs`.

The tests drive the thrax-scenario-test instance, which is thrax-test on simulation time, through
the ops service's own client for the Scenario's instance. They stand in for the Ground Station
Emulator: Frames go to the instance's UDP link, and its Command Frames arrive at localhost.
"""

import os
import socket
import time
import urllib.parse
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.ops.scenario_services import ScenarioYamcs
from thrax.ops.tests.recorded_frames import HOUSEKEEPING_FRAME, LOW_CHARGE_FRAME
from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
INSTANCE = "thrax-scenario-test"
YAMCS_FRAMES = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10023)
COMMANDS_FROM_YAMCS = ("127.0.0.1", 10024)
EPOCH = datetime(2026, 10, 28, 3, 0, tzinfo=UTC)
WAIT_S = 20
BUCKET = "payload-scenario-test"


@pytest.fixture
def yamcs() -> ScenarioYamcs:
    return ScenarioYamcs(YAMCS_URL, instance=INSTANCE, bucket=BUCKET)


@pytest.fixture
def uplink() -> Iterator[socket.socket]:
    """Where the instance's TC Frames arrive."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(COMMANDS_FROM_YAMCS)
        receiver.settimeout(5)
        yield receiver


def api(path: str) -> str:
    return f"{YAMCS_URL}/api/{path}"


def wait_for(read, *, wait_s: float = WAIT_S):
    """Return `read()` once it is truthy, or its last answer after `wait_s`."""
    deadline = time.monotonic() + wait_s
    while True:
        answer = read()
        if answer or time.monotonic() > deadline:
            return answer
        time.sleep(0.5)


def send_ping() -> str:
    """Send PING as the Commanding screen does: issue it, then accept it from the queue."""
    issued = httpx2.post(
        api(f"processors/{INSTANCE}/realtime/commands/BALKAN2/PING"), json={"args": {}}, timeout=10
    )
    issued.raise_for_status()
    command_id = issued.json()["id"]
    httpx2.post(
        api(f"processors/{INSTANCE}/realtime/queues/next-pass/commands/{command_id}:accept"),
        timeout=10,
    ).raise_for_status()
    return command_id


def history(command_id: str) -> dict[str, str]:
    response = httpx2.get(
        api(f"archive/{INSTANCE}/commands/{urllib.parse.quote(command_id, safe='')}"), timeout=10
    )
    response.raise_for_status()
    return {
        attribute["name"]: attribute["value"].get("stringValue", "")
        for attribute in response.json().get("attr", [])
    }


def test_the_time_starts_at_a_chosen_epoch_and_runs_at_its_speed(yamcs):
    yamcs.set_time(EPOCH, 60)
    started = time.monotonic()
    time.sleep(2)
    advanced = yamcs.mission_time() - EPOCH
    real = time.monotonic() - started

    assert 50 * real <= advanced.total_seconds() <= 70 * real + 5


def test_speed_zero_holds_the_time_where_it_was_set(yamcs):
    yamcs.set_time(EPOCH, 0)
    time.sleep(1.5)

    assert yamcs.mission_time() == EPOCH


def test_the_time_moves_back_for_a_second_run_at_the_same_epoch(yamcs):
    yamcs.set_time(EPOCH + timedelta(days=1), 10)
    time.sleep(0.5)
    yamcs.set_time(EPOCH, 1)

    assert EPOCH <= yamcs.mission_time() < EPOCH + timedelta(seconds=5)


def test_a_verification_timeout_runs_on_real_time_not_scenario_time(yamcs, uplink):
    """At 60x, PING's 10 s acceptance window still lasts 10 real seconds.

    So a Command's window is longer in Scenario time while the clock runs fast. Commands reach
    the spacecraft only in a Pass, which holds the clock at 1x, so there the two agree.
    """
    yamcs.set_time(EPOCH, 60)
    sent = time.monotonic()
    command_id = send_ping()
    uplink.recvfrom(2048)

    timed_out = wait_for(lambda: history(command_id).get("Verifier_Acceptance_Status") == "TIMEOUT")
    real = time.monotonic() - sent

    assert timed_out
    assert 9 <= real <= WAIT_S


def test_clearing_the_archive_leaves_nothing_of_the_last_run(yamcs, uplink):
    yamcs.set_time(EPOCH, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(HOUSEKEEPING_FRAME, YAMCS_FRAMES)
    send_ping()
    uplink.recvfrom(2048)

    def packets() -> list:
        response = httpx2.get(api(f"archive/{INSTANCE}/packets"), timeout=10)
        return response.json().get("packet", [])

    def commands() -> list:
        response = httpx2.get(api(f"archive/{INSTANCE}/commands"), timeout=10)
        return response.json().get("commands", [])

    def realtime_soc() -> dict:
        response = httpx2.get(
            api(f"processors/{INSTANCE}/realtime/parameters/BALKAN2/BAT_SOC"), timeout=10
        )
        return response.json() if response.is_success else {}

    def objects() -> list:
        response = httpx2.get(api(f"storage/buckets/{BUCKET}/objects"), timeout=10)
        return response.json().get("objects", [])

    httpx2.post(
        api(f"storage/buckets/{BUCKET}/objects/IMG-000001-PAN"),
        content=b"the last run's",
        headers={"Content-Type": "application/octet-stream"},
        timeout=10,
    ).raise_for_status()
    assert wait_for(packets) and commands() and wait_for(lambda: realtime_soc().get("engValue"))
    assert objects()

    yamcs.clear()
    running = wait_for(
        lambda: httpx2.get(api(f"instances/{INSTANCE}"), timeout=10).json()["state"] == "RUNNING"
    )
    yamcs.set_time(EPOCH, 1)

    assert running
    assert packets() == []
    assert objects() == []
    assert commands() == []
    assert "engValue" not in realtime_soc()
    archived = httpx2.get(
        api(f"archive/{INSTANCE}/parameters/BALKAN2/BAT_SOC"),
        params={"start": (EPOCH - timedelta(minutes=1)).isoformat(), "source": "ParameterArchive"},
        timeout=10,
    ).json()
    assert archived.get("parameter", []) == []


def test_an_alarm_still_open_when_a_run_ends_leaves_nothing_for_the_next(yamcs):
    ops = YamcsClient(YAMCS_URL, instance=INSTANCE)
    yamcs.clear()
    yamcs.set_time(EPOCH, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        for _ in range(3):
            sender.sendto(LOW_CHARGE_FRAME, YAMCS_FRAMES)
            time.sleep(0.2)

    def archived() -> list[dict]:
        return httpx2.get(api(f"archive/{INSTANCE}/alarms"), timeout=10).json().get("alarms", [])

    assert wait_for(lambda: [alarm for alarm in archived() if alarm["type"] == "PARAMETER"])

    yamcs.clear()

    assert archived() == []
    assert ops.alarms_since(EPOCH - timedelta(days=365)) == []


def test_onboard_offset_is_a_local_parameter_ops_can_set():
    client = YamcsClient(YAMCS_URL, instance=INSTANCE)

    def value() -> float | None:
        # The instance may still be coming back from the last test's clear, so set it again.
        client.set_onboard_offset(-598.75)
        answer = httpx2.get(
            api(f"processors/{INSTANCE}/realtime/parameters/BALKAN2/ONBOARD_OFFSET"), timeout=10
        ).json()
        return answer.get("engValue", {}).get("doubleValue")

    assert wait_for(value) == -598.75


def test_an_ops_event_raises_its_alarm_in_every_run(yamcs):
    """Yamcs's event API keeps the stream it first wrote to, which each run's restart closes."""
    ops = YamcsClient(YAMCS_URL, instance=INSTANCE)
    for run in ("first", "second", "third"):
        yamcs.clear()
        event_type = f"{run}-run"

        assert ops.post_event("WARNING", event_type, f"Raised in the {run} run")

        assert wait_for(ops.raised_event_alarms, wait_s=5) == {event_type: "WARN"}
        archived = httpx2.get(api(f"archive/{INSTANCE}/events"), timeout=10).json()["events"]
        assert [event.get("type") for event in archived].count(event_type) == 1
