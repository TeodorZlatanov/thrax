"""The pass log (D14): one JSON line per finished Pass, kept forever in the stations' folder."""

import logging
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ValidationError

PASS_LOG_FILE_NAME = "pass-log.jsonl"
MOST_PASSES = 100
"""The most passes one read returns."""

logger = logging.getLogger(__name__)


class LoggedPass(BaseModel):
    """A finished Pass at one station: its totals and the best Link margins seen during it."""

    station_id: str
    station_name: str
    aos: datetime
    los: datetime
    """The first position below the mask, or, for a cut Pass, the last position before the stop."""
    frames_received: int
    frames_lost: int
    command_frames_sent: int
    best_link_margin_db: float
    best_uplink_margin_db: float | None
    """None for a receive-only station."""
    best_sband_margin_db: float | None = None
    """None for a station without S-band, and in a pass log from before S-band."""
    cut: bool
    """True when the emulator stopped during the Pass, so its LOS is the stop's."""


class PassLog:
    """The pass log file in `folder`; only the Ground Station Emulator writes it."""

    def __init__(self, folder: Path) -> None:
        """Keep the log in `folder`, which must exist and be writable."""
        self._file = folder / PASS_LOG_FILE_NAME

    def append(self, logged: LoggedPass) -> None:
        """Add one Pass at the end; earlier lines are never rewritten."""
        with self._file.open("a", encoding="utf-8") as log:
            log.write(logged.model_dump_json() + "\n")

    def clear(self) -> None:
        """Empty the log; only a Scenario run's emulator does, at the run's start."""
        self._file.unlink(missing_ok=True)

    def newest(self, limit: int) -> list[LoggedPass]:
        """Return up to `limit` passes, the latest LOS first; a line that can't be read is skipped.

        At a few dozen passes a day the file stays under a megabyte a year, so it is read whole.
        """
        try:
            lines = self._file.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        passes = []
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                passes.append(LoggedPass.model_validate_json(line))
            except ValidationError as error:
                logger.warning("Pass log line %d is unreadable (%s); skipped", number, error)
        passes.sort(key=lambda logged: logged.los, reverse=True)
        return passes[:limit]
