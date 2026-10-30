"""The ops service's ranges read against the real Yamcs: `./manage.py test-yamcs`.

The thrax-test instance's archive holds the Housekeeping the decoding tests send, at times in
2020, with the Mode both NOMINAL and SAFE.
"""

import os
from datetime import UTC, datetime

import pytest

from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")


def test_the_modes_value_ranges_read_in_order_with_their_samples():
    ranges = YamcsClient(YAMCS_URL, instance="thrax-test").value_ranges(
        "OBC_MODE", datetime(2020, 1, 1, tzinfo=UTC)
    )

    assert ranges
    assert {each.value for each in ranges} >= {"NOMINAL", "SAFE"}
    assert [each.start for each in ranges] == sorted(each.start for each in ranges)
    assert all(each.samples >= 1 for each in ranges)
