"""The Logbook's mode entries: each change of the Mode and the ADCS mode, at its own time."""

from collections.abc import Callable
from datetime import datetime, timedelta
from itertools import pairwise

from thrax.ops.logbook import AutomaticEntry, Logbook
from thrax.ops.yamcs_client import ValueRange, YamcsSource

LOOK_BACK = timedelta(days=7)
"""How far back each check reads: a Dump brings down at most the Onboard store's 7 days."""

MODES = {
    "OBC_MODE": ("Mode", frozenset({"NOMINAL", "SAFE"})),
    "ADCS_MODE": ("ADCS mode", frozenset({"DETUMBLE", "SUN", "NADIR"})),
}
"""Each parameter followed, the name its entries give it, and the values that are real modes."""


def _steady(ranges: list[ValueRange], modes: frozenset[str]) -> list[ValueRange]:
    """The ranges that show a real mode in at least two samples.

    Packets decoded against the wrong Housekeeping layout show values that aren't modes, or
    one-sample flickers between them. A real mode lasts many samples: safe mode lasts at least
    until a Command ends it in a later Pass.
    """
    return [each for each in ranges if each.value in modes and each.samples >= 2]


class ModeWatcher:
    """Writes an entry for each change of the Mode and the ADCS mode, once, at its own time."""

    def __init__(self, yamcs: YamcsSource, logbook: Logbook, now: Callable[[], datetime]) -> None:
        """Read `yamcs` and write to `logbook`; `now` sets how far back each check reads."""
        self._yamcs = yamcs
        self._logbook = logbook
        self._now = now

    def check(self) -> None:
        """Write each change found in the last 7 days that has no entry yet."""
        start = self._now() - LOOK_BACK
        for parameter, (name, modes) in MODES.items():
            ranges = _steady(self._yamcs.value_ranges(parameter, start) or [], modes)
            for before, after in pairwise(ranges):
                if before.value == after.value:
                    continue
                self._logbook.add_automatic(
                    AutomaticEntry(
                        at=after.start,
                        kind="mode",
                        text=f"{name} {before.value} → {after.value}",
                        subject_kind="parameter",
                        subject_id=parameter,
                        source_key=f"mode:{parameter}:{after.start.isoformat()}",
                    )
                )
