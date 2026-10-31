"""ONBOARD_OFFSET: measured from the newest live Housekeeping, set once for each new packet."""

from datetime import UTC, datetime

from thrax.ops.offset_watcher import OffsetWatcher
from thrax.ops.tests.fakes import FakeYamcs
from thrax.ops.yamcs_client import MeasuredOffset, onboard_offset_of


def test_the_offset_is_the_live_values_onboard_time_less_its_receipt():
    offset = onboard_offset_of(
        {
            "generationTime": "2026-10-31T09:20:04.000Z",
            "acquisitionTime": "2026-10-31T09:20:02.840Z",
        }
    )

    assert offset.seconds == 1.16
    assert offset.received_at == datetime(2026, 10, 31, 9, 20, 2, 840000, tzinfo=UTC)


def test_the_watcher_sets_each_new_measurement_once():
    yamcs = FakeYamcs()
    watcher = OffsetWatcher(yamcs)
    yamcs.offset = MeasuredOffset(seconds=1.2, received_at=datetime(2026, 10, 31, 9, tzinfo=UTC))

    watcher.check()
    watcher.check()
    yamcs.offset = MeasuredOffset(
        seconds=-598.8, received_at=datetime(2026, 10, 31, 9, 0, 1, tzinfo=UTC)
    )
    watcher.check()

    assert yamcs.offsets_set == [1.2, -598.8]
