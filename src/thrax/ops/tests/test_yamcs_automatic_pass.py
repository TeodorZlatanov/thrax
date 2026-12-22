"""An Automatic Pass's Commands and Dumps against the real Yamcs: `./manage.py test-yamcs`.

The thrax-test instance's TC link sends to a port nobody listens on, so a released Command goes
up and then times out, which is all these tests need.
"""

import os
import socket
import time
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.ops.tests.recorded_frames import DUMPED_HOUSEKEEPING_FRAME, LATER_HOUSEKEEPING_FRAME
from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
YAMCS_FRAMES = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10017)
INSTANCE = "thrax-test"
REALTIME = f"{YAMCS_URL}/api/processors/{INSTANCE}/realtime"
QUEUE = f"{REALTIME}/queues/next-pass/commands"
YAMCS = YamcsClient(YAMCS_URL, instance=INSTANCE)
DUMPED_AT = datetime(2019, 6, 1, 13, 0, tzinfo=UTC)
LIVE_AT = datetime(2019, 6, 1, 13, 30, tzinfo=UTC)


def test_an_automatic_command_goes_up_at_once_and_says_who_sent_it():
    start = datetime.now(UTC) - timedelta(seconds=5)

    command_id = YAMCS.send_automatic("PING", {}, station="Svalbard")

    assert command_id is not None
    records = {record.id: record for record in YAMCS.commands_since(start) or []}
    assert records[command_id].origin == "automatic-pass"
    assert records[command_id].station == "Svalbard"
    assert not records[command_id].waiting_in_queue
    held = YAMCS.held_command_ids()
    assert held is not None and command_id not in held


def test_the_operators_held_command_stays_held_after_an_automatic_one():
    issued = httpx2.post(f"{REALTIME}/commands/BALKAN2/PING", json={"args": {}})
    issued.raise_for_status()
    operators = issued.json()["id"]

    try:
        YAMCS.send_automatic("PING", {}, station="Svalbard")
        held = YAMCS.held_command_ids()
    finally:
        httpx2.post(f"{QUEUE}/{operators}:reject").raise_for_status()

    assert held is not None and operators in held


def _archived(frame: bytes, at: datetime) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(frame, YAMCS_FRAMES)
    deadline = time.monotonic() + 15
    while not any(
        abs(packet.generated_at - at) < timedelta(seconds=1)
        for packet in YAMCS.packets_since("/BALKAN2/housekeeping", at - timedelta(seconds=1)) or []
    ):
        assert time.monotonic() < deadline, "The packet never reached the archive"
        time.sleep(0.5)


def test_the_newest_dumped_sample_is_told_from_a_newer_live_one():
    _archived(DUMPED_HOUSEKEEPING_FRAME, DUMPED_AT)
    _archived(LATER_HOUSEKEEPING_FRAME, LIVE_AT)

    end = LIVE_AT + timedelta(minutes=5)
    found = YAMCS.newest_dumped_in(DUMPED_AT - timedelta(minutes=30), end)
    none_after = YAMCS.newest_dumped_in(DUMPED_AT + timedelta(minutes=1), end)

    assert found is not None
    # Yamcs reads the packet's time a millisecond late.
    assert abs(found - DUMPED_AT) < timedelta(seconds=1)
    assert none_after == DUMPED_AT + timedelta(minutes=1)


def test_a_held_command_is_taken_out_once_and_then_is_out_of_the_queue():
    issued = httpx2.post(f"{REALTIME}/commands/BALKAN2/PING", json={"args": {}})
    issued.raise_for_status()
    command_id = issued.json()["id"]

    first = YAMCS.reject_held([command_id])
    again = YAMCS.reject_held([command_id])

    held = YAMCS.held_command_ids()
    assert first and again
    assert held is not None and command_id not in held
