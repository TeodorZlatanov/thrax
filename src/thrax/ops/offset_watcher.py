"""ONBOARD_OFFSET: the onboard clock's offset as Telemetry, set by `ops` in each mission's Yamcs.

No packet carries the offset: the Onboard Software doesn't know its own error. `ops` measures it
from each new live Housekeeping packet and sets the local parameter, so a Procedure
check or a Scenario's "recovered when" can read it like any other value.
"""

from datetime import datetime

from thrax.ops.yamcs_client import YamcsSource


class OffsetWatcher:
    """Sets ONBOARD_OFFSET once for each new Housekeeping packet in one mission's Yamcs."""

    def __init__(self, yamcs: YamcsSource) -> None:
        """Measure and set the offset in `yamcs`'s instance."""
        self._yamcs = yamcs
        self._measured: datetime | None = None

    def check(self) -> None:
        """Set the offset from the newest packet, if it arrived after the last one measured."""
        offset = self._yamcs.onboard_offset()
        if offset is None or offset.received_at == self._measured:
            return
        if self._yamcs.set_onboard_offset(offset.seconds):
            self._measured = offset.received_at
