"""The Logbook's entries of what the Operator sets for a spacecraft: Automatic Passes, priority."""

from collections.abc import Callable
from datetime import datetime

from thrax.fleet.registry import FleetSpacecraft
from thrax.made_by import MadeBy
from thrax.ops.fleet_client import KnownFleet
from thrax.ops.logbook import AutomaticEntry, Logbook


def _settings(
    spacecraft: FleetSpacecraft,
) -> list[tuple[str, datetime | None, MadeBy | None, str]]:
    """Each setting's name in its entry's key, when and by whom, and what the entry says."""
    return [
        (
            "automatic-passes",
            spacecraft.automatic_passes_turned_at,
            spacecraft.automatic_passes_turned_by,
            f"Automatic Passes {'on' if spacecraft.automatic_passes else 'off'}",
        ),
        (
            "priority",
            spacecraft.priority_set_at,
            spacecraft.priority_set_by,
            f"Priority {spacecraft.priority.capitalize()}",
        ),
    ]


class FleetSettingWatcher:
    """Writes each change of a spacecraft's settings in its Logbook, once."""

    def __init__(self, fleet: KnownFleet, logbook_of: Callable[[str], Logbook]) -> None:
        """Read `fleet`, and write to the Logbook `logbook_of` gives for a mission."""
        self._fleet = fleet
        self._logbook_of = logbook_of
        self._written: set[str] = set()

    def check(self) -> None:
        """Write the entry of each setting's last change that has none yet."""
        for spacecraft in self._fleet.refresh():
            for name, changed_at, by, text in _settings(spacecraft):
                if changed_at is None:
                    continue
                source_key = f"{name}:{spacecraft.norad_id}:{changed_at.isoformat()}"
                if source_key in self._written:
                    continue
                self._logbook_of(spacecraft.mission).add_automatic(
                    AutomaticEntry(
                        at=changed_at,
                        kind="pass",
                        text=text,
                        subject_kind="spacecraft",
                        subject_id=str(spacecraft.norad_id),
                        source_key=source_key,
                        by=by,
                    )
                )
                self._written.add(source_key)
