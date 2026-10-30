"""The ops service's alarm archive read against the real Yamcs: `./manage.py test-yamcs`.

The thrax-test instance's archive holds the alarms test_yamcs_alarms.py raises, at times in 2021:
State of charge and safe mode alarms, some acknowledged with a comment, one from a Dump.
"""

import os
from datetime import UTC, datetime

import pytest

from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")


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
