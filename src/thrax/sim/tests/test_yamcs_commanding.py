"""Commands through the real Yamcs and the Onboard Software: `./manage.py test-yamcs`.

The test stands in for the Ground Station Emulator on the thrax-test instance. It sends PING through
Yamcs's API, catches the TC Frame Yamcs sends to localhost (the tests run in Yamcs's own network
namespace), hands it to the Onboard Software, and sends the reports back as TM Frames. Command
verification is then read from Yamcs's command history.
"""

import os
import socket
import struct
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.sim.ccsds import gps_seconds, tm_frame
from thrax.sim.housekeeping import OnboardMode, SafeReason, ScheduleState
from thrax.sim.onboard.schedule import decode_insert
from thrax.sim.onboard.software import OnboardSoftware
from thrax.sim.onboard.telecommand import decode_tc_frame, decode_tc_packet
from thrax.sim.tests.command_by_hand import ping_frame_by_hand
from thrax.sim.tests.onboard import onboard_software
from thrax.sim.tests.recorded_ping import with_packet

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
YAMCS_INSTANCE = "thrax-test"
YAMCS_FRAMES = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10017)
COMMANDS_FROM_YAMCS = ("127.0.0.1", 10019)
HISTORY_WAIT_S = 15
QUEUE_URL = f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/realtime/queues/next-pass"
LIVE_MISSION_START = datetime(2026, 5, 3, tzinfo=UTC)


@pytest.fixture
def uplink() -> Iterator[socket.socket]:
    """Where the thrax-test instance's TC Frames arrive."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(COMMANDS_FROM_YAMCS)
        receiver.settimeout(5)
        yield receiver


def queue_command(
    name: str, arguments: dict[str, object] | None = None, *, run_at: datetime | None = None
) -> str:
    """Issue a Command through Yamcs's API, where it waits in the held queue; return its ID.

    With `run_at`, Yamcs wraps it in a TC[11,4] insert for the Onboard Schedule.
    """
    request: dict[str, object] = {"args": arguments or {}}
    if run_at is not None:
        stamp = run_at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
        request["extra"] = {"pus11ScheduleAt": {"type": "STRING", "stringValue": stamp}}
    response = httpx2.post(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/realtime/commands/BALKAN2/{name}",
        json=request,
        timeout=10,
    )
    response.raise_for_status()
    return response.json()["id"]


def release(command_id: str, action: str = "accept") -> None:
    """Accept or reject a Command waiting in the next-pass queue."""
    response = httpx2.post(
        f"{QUEUE_URL}/commands/{command_id}:{action}",
        timeout=10,
    )
    response.raise_for_status()


def send_command(name: str, arguments: dict[str, object] | None = None) -> str:
    """Send a Command as the Commanding screen's Send does: issue it, then accept it at once."""
    command_id = queue_command(name, arguments)
    release(command_id)
    return command_id


def send_ping() -> str:
    """Send PING through Yamcs's API, and return its command ID."""
    return send_command("PING")


def history(command_id: str) -> dict[str, str | int]:
    """Return the command history entry's attributes as plain values."""
    response = httpx2.get(
        f"{YAMCS_URL}/api/archive/{YAMCS_INSTANCE}/commands/{command_id}", timeout=10
    )
    response.raise_for_status()
    return {
        attribute["name"]: next(value for key, value in attribute["value"].items() if key != "type")
        for attribute in response.json().get("attr", [])
    }


def history_once(command_id: str, key: str, *, wait_s: float = HISTORY_WAIT_S) -> dict:
    """Return the history once `key` has a status other than PENDING, waiting for it."""
    deadline = time.monotonic() + wait_s
    while True:
        attributes = history(command_id)
        if attributes.get(key) not in (None, "PENDING") or time.monotonic() > deadline:
            return attributes
        time.sleep(0.5)


def downlink(software: OnboardSoftware) -> None:
    """Send every waiting report down to Yamcs, one TM Frame each."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        for count, report in enumerate(software.take_reports(10_000), start=1):
            frame = tm_frame([report.packet(count)], master_count=count, virtual_count=count)
            sender.sendto(frame, YAMCS_FRAMES)


def test_ping_goes_up_decodes_onboard_and_completes(uplink):
    command_id = send_ping()
    frame, _ = uplink.recvfrom(2048)

    command = decode_tc_frame(frame)
    assert (command.service, command.subtype) == (17, 1)
    assert command.sequence_count == history(command_id)["ccsds-seqcount"]

    software = onboard_software()
    software.receive(frame, datetime.now(UTC))
    downlink(software)

    attributes = history_once(command_id, "Verifier_Completion_Status")
    assert attributes["Acknowledge_Sent_Status"] == "OK"
    assert attributes["Verifier_Acceptance_Status"] == "OK"
    assert attributes["Verifier_Completion_Status"] == "OK"


def test_an_unanswered_ping_times_out_at_acceptance_after_10_s(uplink):
    command_id = send_ping()
    uplink.recvfrom(2048)

    attributes = history_once(command_id, "Verifier_Acceptance_Status")

    assert attributes["Verifier_Acceptance_Status"] == "TIMEOUT"
    sent = datetime.fromisoformat(str(attributes["Acknowledge_Sent_Time"]))
    timed_out = datetime.fromisoformat(str(attributes["Verifier_Acceptance_Time"]))
    assert 9.5 < (timed_out - sent).total_seconds() < 11


def test_an_acceptance_failure_report_fails_the_command_with_its_reason(uplink):
    command_id = send_ping()
    frame, _ = uplink.recvfrom(2048)
    # The same Command, but with a subtype the Onboard Software doesn't know.
    packet = bytearray(frame[5:-2])
    packet[8] = 99

    software = onboard_software()
    software.receive(with_packet(frame, bytes(packet)), datetime.now(UTC))
    downlink(software)

    attributes = history_once(command_id, "Verifier_Acceptance_Status")
    assert attributes["Verifier_Acceptance_Status"] == "NOK"
    assert attributes["Verifier_Acceptance_Message"] == "unknown Command"


def test_every_octet_yamcs_sends_matches_the_hand_method(uplink):
    send_ping()
    frame, _ = uplink.recvfrom(2048)

    # Sign-off check 4: both CRCs included, for whatever sequence count Yamcs gave it.
    assert frame == ping_frame_by_hand(decode_tc_frame(frame).sequence_count)


@pytest.mark.parametrize(
    ("mode", "expected"), [("SAFE", OnboardMode.SAFE), ("NOMINAL", OnboardMode.NOMINAL)]
)
def test_set_mode_decodes_onboard_to_the_mode_sent(uplink, mode, expected):
    send_command("SET_MODE", {"mode": mode})
    frame, _ = uplink.recvfrom(2048)

    command = decode_tc_frame(frame)
    assert (command.service, command.subtype) == (8, 1)
    assert command.application_data == bytes([0, 1, expected])
    software = onboard_software()
    software.enter_safe_mode(
        SafeReason.LOW_CHARGE, datetime.now(UTC)
    ) if mode == "NOMINAL" else None
    software.receive(frame, datetime.now(UTC))
    assert software.state.mode is expected


@pytest.mark.parametrize(
    ("name", "arguments", "service", "subtype", "application_data"),
    [
        ("TX_ON", {}, 8, 1, bytes([0, 2])),
        ("TX_OFF", {}, 8, 1, bytes([0, 3])),
        ("HK_ON", {}, 3, 5, bytes([1])),
        ("HK_OFF", {}, 3, 6, bytes([1])),
        ("HK_INTERVAL", {"interval": 60}, 3, 31, bytes([1, 0, 60])),
        ("CLEAR_STORE", {}, 15, 11, bytes([1, 0xFF, 0xFF, 0xFF, 0xFF])),
        ("SET_ONBOARD_TIME", {}, 9, 128, b""),
        ("ADCS_MODE", {"mode": "DETUMBLE"}, 8, 1, bytes([0, 4, 1])),
        ("ADCS_MODE", {"mode": "SUN"}, 8, 1, bytes([0, 4, 2])),
        ("ADCS_MODE", {"mode": "NADIR"}, 8, 1, bytes([0, 4, 3])),
        ("HEATER", {"mode": "AUTO"}, 8, 1, bytes([0, 5, 1])),
        ("HEATER", {"mode": "OFF"}, 8, 1, bytes([0, 5, 2])),
        ("IMG_CAPTURE", {"bands": "PAN"}, 8, 1, bytes([0, 6, 1])),
        ("IMG_CAPTURE", {"bands": "ALL"}, 8, 1, bytes([0, 6, 2])),
        ("SBAND_TX", {"state": "ON"}, 8, 1, bytes([0, 9, 1])),
        ("SBAND_TX", {"state": "OFF"}, 8, 1, bytes([0, 9, 2])),
        # Sofia, as signed micro-degrees: 42697700 and 23321900.
        (
            "ADCS_TARGET",
            {"latitude": 42.6977, "longitude": 23.3219},
            8,
            1,
            bytes([0, 11])
            + (42_697_700).to_bytes(4, signed=True)
            + (23_321_900).to_bytes(4, signed=True),
        ),
        (
            "ADCS_TARGET",
            {"latitude": -33.9249, "longitude": -70.8733},
            8,
            1,
            bytes([0, 11])
            + (-33_924_900).to_bytes(4, signed=True)
            + (-70_873_300).to_bytes(4, signed=True),
        ),
    ],
)
def test_each_command_decodes_onboard_to_what_was_sent(
    uplink, name, arguments, service, subtype, application_data
):
    send_command(name, arguments)
    frame, _ = uplink.recvfrom(2048)

    command = decode_tc_frame(frame)

    assert (command.service, command.subtype) == (service, subtype)
    assert command.application_data == application_data
    software = onboard_software()
    software.receive(frame, datetime.now(UTC))
    assert [(r.service, r.subtype) for r in software.take_reports(10_000)] == [(1, 1), (1, 7)]


@pytest.mark.parametrize("interval", [0, 61])
def test_yamcs_refuses_an_interval_out_of_range(interval):
    response = httpx2.post(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/realtime/commands/BALKAN2/HK_INTERVAL",
        json={"args": {"interval": interval}},
        timeout=10,
    )

    assert response.status_code == 400
    assert "not in the range [1,60]" in response.json()["msg"]


@pytest.mark.parametrize(("latitude", "longitude"), [(90.5, 0), (0, 180.5)])
def test_yamcs_refuses_a_target_off_the_earth(latitude, longitude):
    response = httpx2.post(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/realtime/commands/BALKAN2/ADCS_TARGET",
        json={"args": {"latitude": latitude, "longitude": longitude}},
        timeout=10,
    )

    assert response.status_code == 400


@pytest.mark.parametrize("mode", ["0", "4", "TARGET", "SPIN"])
def test_yamcs_refuses_an_adcs_mode_it_doesnt_know(mode):
    response = httpx2.post(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/realtime/commands/BALKAN2/ADCS_MODE",
        json={"args": {"mode": mode}},
        timeout=10,
    )

    assert response.status_code == 400


def held() -> list[str]:
    response = httpx2.get(f"{QUEUE_URL}/commands", timeout=10)
    response.raise_for_status()
    return [command["id"] for command in response.json().get("commands", [])]


def test_a_queued_command_waits_and_goes_up_once_accepted(uplink):
    command_id = queue_command("PING")

    assert command_id in held()
    with pytest.raises(TimeoutError):
        uplink.settimeout(1)
        uplink.recvfrom(2048)

    release(command_id)
    uplink.settimeout(5)
    frame, _ = uplink.recvfrom(2048)
    assert decode_tc_frame(frame).sequence_count == history(command_id)["ccsds-seqcount"]
    assert command_id not in held()


def test_a_rejected_command_never_goes_up_and_records_why():
    command_id = queue_command("PING")

    release(command_id, "reject")

    attributes = history(command_id)
    assert attributes["Acknowledge_Released_Status"] == "NOK"
    assert str(attributes["Acknowledge_Released_Message"]).startswith("Rejected by")
    assert command_id not in held()


def test_a_time_tagged_ping_goes_up_inside_an_insert_and_completes_once_stored(uplink):
    run_at = (datetime.now(UTC) + timedelta(hours=1)).replace(microsecond=250_000)
    command_id = queue_command("PING", run_at=run_at)
    release(command_id)
    frame, _ = uplink.recvfrom(2048)

    insert = decode_tc_frame(frame)
    entry = decode_insert(insert.application_data)
    inner = decode_tc_packet(entry.packet)
    attributes = history(command_id)
    assert (insert.service, insert.subtype) == (11, 4)
    assert insert.sequence_count == attributes["pus11CcsdsSeqCount"]
    assert entry.release_time == run_at
    assert (inner.service, inner.subtype) == (17, 1)
    assert inner.sequence_count == attributes["ccsds-seqcount"]

    software = onboard_software()
    software.receive(frame, datetime.now(UTC))
    downlink(software)

    attributes = history_once(command_id, "Verifier_Completion_Status")
    assert attributes["Verifier_Acceptance_Status"] == "OK"
    assert attributes["Verifier_Completion_Status"] == "OK"
    assert len(software.state.schedule) == 1


def test_an_insert_refused_onboard_fails_with_its_reason(uplink):
    command_id = queue_command("PING", run_at=datetime.now(UTC) + timedelta(hours=1))
    release(command_id)
    frame, _ = uplink.recvfrom(2048)

    software = onboard_software()
    # By the time it arrives, its time has passed.
    software.receive(frame, datetime.now(UTC) + timedelta(hours=2))
    downlink(software)

    attributes = history_once(command_id, "Verifier_Acceptance_Status")
    assert attributes["Verifier_Acceptance_Status"] == "NOK"
    assert attributes["Verifier_Acceptance_Message"] == "its time has passed"


def test_an_entry_deleted_through_yamcs_leaves_the_onboard_schedule(uplink):
    insert_id = queue_command("PING", run_at=datetime.now(UTC) + timedelta(hours=1))
    release(insert_id)
    insert, _ = uplink.recvfrom(2048)
    software = onboard_software()
    software.receive(insert, datetime.now(UTC))
    software.take_reports(10_000)
    sequence_count = history(insert_id)["ccsds-seqcount"]

    delete_id = send_command(
        "SCHEDULE_DELETE", {"entry_apid": 100, "entry_sequence_count": sequence_count}
    )
    delete, _ = uplink.recvfrom(2048)
    software.receive(delete, datetime.now(UTC))
    downlink(software)

    attributes = history_once(delete_id, "Verifier_Completion_Status")
    assert attributes["Verifier_Completion_Status"] == "OK"
    assert software.state.schedule == ()


def test_enable_in_safe_mode_fails_through_yamcs_with_its_reason(uplink):
    command_id = send_command("SCHEDULE_ENABLE")
    frame, _ = uplink.recvfrom(2048)

    software = onboard_software()
    software.enter_safe_mode(SafeReason.COMMANDED, datetime.now(UTC))
    software.receive(frame, datetime.now(UTC))
    downlink(software)

    attributes = history_once(command_id, "Verifier_Acceptance_Status")
    assert attributes["Verifier_Acceptance_Message"] == "not allowed in safe mode"


def test_disable_decodes_onboard_and_completes(uplink):
    command_id = send_command("SCHEDULE_DISABLE")
    frame, _ = uplink.recvfrom(2048)

    software = onboard_software()
    software.receive(frame, datetime.now(UTC))
    downlink(software)

    assert (
        history_once(command_id, "Verifier_Completion_Status")["Verifier_Completion_Status"] == "OK"
    )
    assert software.state.schedule_state is ScheduleState.DISABLED


def test_dump_carries_its_span_as_gps_seconds_of_onboard_time(uplink):
    start = datetime(2026, 10, 30, 3, 0, tzinfo=UTC)
    end = datetime(2026, 10, 30, 9, 30, tzinfo=UTC)
    send_command(
        "DUMP",
        {
            "from": start.isoformat().replace("+00:00", "Z"),
            "to": end.isoformat().replace("+00:00", "Z"),
        },
    )
    frame, _ = uplink.recvfrom(2048)

    command = decode_tc_frame(frame)

    assert (command.service, command.subtype) == (15, 9)
    assert command.application_data == bytes([1]) + struct.pack(
        ">II", gps_seconds(start), gps_seconds(end)
    )
