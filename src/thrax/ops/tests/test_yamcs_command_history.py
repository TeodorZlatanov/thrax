"""The ops service's Yamcs client against the real Yamcs: `./manage.py test-yamcs`.

A Command waits in the thrax-test instance's held queue, so it is still on its way; rejecting it
ends it, as REMOVED.
"""

import os
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
INSTANCE = "thrax-test"


def test_a_held_command_is_on_its_way_until_it_is_removed_from_the_queue():
    start = datetime.now(UTC) - timedelta(seconds=5)
    issued = httpx2.post(
        f"{YAMCS_URL}/api/processors/{INSTANCE}/realtime/commands/BALKAN2/PING",
        json={"args": {}},
        timeout=10,
    )
    issued.raise_for_status()
    command_id = issued.json()["id"]
    client = YamcsClient(YAMCS_URL, instance=INSTANCE)

    waiting = {record.id: record for record in client.commands_since(start) or []}
    held = client.held_command_ids()
    httpx2.post(
        f"{YAMCS_URL}/api/processors/{INSTANCE}/realtime/queues/next-pass/commands/"
        f"{command_id}:reject",
        timeout=10,
    ).raise_for_status()
    removed = {record.id: record for record in client.commands_since(start) or []}

    assert waiting[command_id].name == "PING"
    assert waiting[command_id].outcome is None
    assert waiting[command_id].waiting_in_queue
    assert held is not None and command_id in held
    assert removed[command_id].outcome == "REMOVED"
    assert removed[command_id].sent_at >= start
