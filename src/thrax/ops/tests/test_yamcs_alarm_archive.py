"""The ops service's alarm archive read against the real Yamcs: `./manage.py test-yamcs`.

The thrax-test instance's archive holds the alarms test_yamcs_alarms.py raises, at times in 2021:
State of charge and safe mode alarms, some acknowledged with a comment, one from a Dump.
"""

import os
import time
from datetime import UTC, datetime, timedelta

import pytest

from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")


def wait_for(check, *, wait_s: float = 10):
    """Return `check()`'s first truthy result, or its last result once `wait_s` has passed."""
    deadline = time.monotonic() + wait_s
    while True:
        result = check()
        if result or time.monotonic() > deadline:
            return result
        time.sleep(0.5)


def test_the_archived_alarms_read_in_order_with_their_acknowledgements():
    alarms = YamcsClient(YAMCS_URL, instance="thrax-test").alarms_since(
        datetime(2021, 1, 1, tzinfo=UTC)
    )

    assert alarms
    assert {alarm.name for alarm in alarms} >= {"/BALKAN2/BAT_SOC", "/BALKAN2/OBC_MODE"}
    assert {alarm.level for alarm in alarms} == {"WARN", "ALARM"}
    assert [alarm.triggered_at for alarm in alarms] == sorted(a.triggered_at for a in alarms)
    assert "Seen; battery warming up" in {alarm.comment for alarm in alarms}
    assert any(alarm.dumped for alarm in alarms)


def test_an_ops_event_raises_an_alarm_that_an_info_event_puts_back_to_normal():
    yamcs = YamcsClient(YAMCS_URL, instance="thrax-test")
    # A type of its own each run, so no earlier run's alarm is still raised under it.
    event_type = f"test-event-{time.time_ns()}"

    assert yamcs.post_event("WARNING", event_type, "Test: raised")
    assert wait_for(lambda: (yamcs.raised_event_alarms() or {}).get(event_type)) == "WARN"
    assert yamcs.post_event("CRITICAL", event_type, "Test: worse")
    assert wait_for(lambda: (yamcs.raised_event_alarms() or {}).get(event_type) == "ALARM")

    assert yamcs.post_event("INFO", event_type, "Test: back")

    assert wait_for(lambda: event_type not in (yamcs.raised_event_alarms() or {}))
    archived = wait_for(
        lambda: [
            alarm
            for alarm in yamcs.alarms_since(datetime.now(UTC) - timedelta(minutes=5)) or []
            if alarm.name == f"/yamcs/event/ops/{event_type}"
        ]
    )
    assert archived
    assert archived[0].label == "Test: raised"
    assert archived[0].value is None
