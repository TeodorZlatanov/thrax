"""The Live Mission clock state on disk: when the mission began and when the clock last ran.

The Live Mission clock is real UTC, so it is right again the moment the Simulator restarts; the
state records the mission's start and shows how long the platform was off.
"""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

LIVE_MISSION_START = date(2026, 5, 3)
"""BALKAN-2's launch day, when the Live Mission began."""

STATE_FILE_NAME = "clock-state.json"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ClockState:
    """When the Live Mission began, and the Sim Clock time last saved."""

    live_mission_start: date
    saved_at: datetime


class ClockStateStore:
    """The clock state file in the Simulator's state folder; only the Simulator writes it."""

    def __init__(self, folder: Path) -> None:
        """Keep the state in `folder`, which must exist and be writable."""
        self._file = folder / STATE_FILE_NAME

    def load_or_start_fresh(
        self, now: datetime, *, started_on: date = LIVE_MISSION_START
    ) -> ClockState:
        """Return the saved state, or one started on `started_on` if there is no readable file."""
        try:
            saved = json.loads(self._file.read_text())
            return ClockState(
                live_mission_start=date.fromisoformat(saved["live_mission_start"]),
                saved_at=datetime.fromisoformat(saved["saved_at"]),
            )
        except FileNotFoundError:
            logger.info("No clock state at %s; starting a fresh Live Mission", self._file)
        except (ValueError, KeyError, TypeError) as error:
            logger.warning(
                "Clock state at %s is unreadable (%s); starting a fresh Live Mission",
                self._file,
                error,
            )
        return ClockState(live_mission_start=started_on, saved_at=now)

    def save(self, state: ClockState) -> None:
        """Write the state, replacing the file in one step so a crash never leaves half of it."""
        partial = self._file.with_suffix(".partial")
        partial.write_text(
            json.dumps(
                {
                    "live_mission_start": state.live_mission_start.isoformat(),
                    "saved_at": state.saved_at.isoformat(),
                }
            )
        )
        partial.replace(self._file)
