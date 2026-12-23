"""The Operator's Commands through ops's client, against the real Yamcs: `./manage.py test-yamcs`.

The thrax-test instance's TC link sends to a port nobody listens on, so nothing reaches a
spacecraft.
"""

import os
import time
from datetime import UTC, datetime, timedelta

import pytest

from thrax.made_by import MadeBy
from thrax.ops.yamcs_client import (
    OPS_EVENTS,
    ActiveAlarm,
    AlarmRecord,
    YamcsClient,
    YamcsRefused,
    queued_by,
)

pytestmark = pytest.mark.yamcs

YAMCS = YamcsClient(
    os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs"), instance="thrax-test"
)

IVO = MadeBy.model_validate({"account": "7f0c2f8e-3a55-4b3e-9d1a-0d2c5c3a9b11", "role": "operator"})


def test_the_operators_command_is_held_until_released_and_isnt_an_automatic_one():
    start = datetime.now(UTC) - timedelta(seconds=5)
    command_id = YAMCS.issue("PING", {}, None, by=IVO)
    held = YAMCS.held_command_ids()
    YAMCS.release_held(command_id)

    assert held is not None and command_id in held
    records = {record.id: record for record in YAMCS.commands_since(start) or []}
    assert not records[command_id].waiting_in_queue
    assert not records[command_id].from_automatic_pass
    assert queued_by(records[command_id].origin) == IVO
    with pytest.raises(YamcsRefused, match="isn't in the next-pass queue"):
        YAMCS.release_held(command_id)


def test_a_command_for_the_onboard_schedule_is_removed_from_the_queue():
    start = datetime.now(UTC) - timedelta(seconds=5)
    command_id = YAMCS.issue("PING", {}, datetime.now(UTC) + timedelta(hours=1), by=IVO)
    YAMCS.remove_held(command_id)

    records = {record.id: record for record in YAMCS.commands_since(start) or []}
    assert records[command_id].outcome == "REMOVED"


def test_yamcs_says_why_it_refuses_an_argument():
    with pytest.raises(YamcsRefused) as refused:
        YAMCS.issue("SET_MODE", {"mode": "PARTY"}, None, by=IVO)

    assert str(refused.value) != ""


def _alarm(name: str, start: datetime, *, acknowledged: bool) -> AlarmRecord:
    """Wait for the alarm's record in the archive, which Yamcs writes a moment after it."""
    deadline = time.monotonic() + 15
    while True:
        for record in YAMCS.alarms_since(start) or []:
            if record.name == name and (record.acknowledged_at is not None) == acknowledged:
                return record
        assert time.monotonic() < deadline, f"{name} never got there"
        time.sleep(0.5)


def test_an_alarm_is_shelved_unshelved_and_acknowledged_with_its_comment():
    start = datetime.now(UTC) - timedelta(seconds=5)
    event = f"operator-changes-test-{int(time.time())}"
    name = f"{OPS_EVENTS}/{event}"
    assert YAMCS.post_event("WARNING", event, "Raised by a test")
    try:
        raised = _alarm(name, start, acknowledged=False)
        alarm = ActiveAlarm(processor="realtime", name=name, seq_num=raised.seq_num)
        YAMCS.change_alarm(alarm, "shelve", {"shelveDuration": 60_000})
        YAMCS.change_alarm(alarm, "unshelve", {})
        YAMCS.change_alarm(alarm, "acknowledge", {"comment": "Seen by a test"})
        assert _alarm(name, start, acknowledged=True).comment == "Seen by a test"
    finally:
        YAMCS.post_event("INFO", event, "Over")
