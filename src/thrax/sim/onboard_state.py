"""BALKAN-2-SIM's onboard state on disk (D7): what has to survive the Simulator restarting."""

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

STATE_FILE_NAME = "onboard-state.json"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OnboardState:
    """The battery's energy at a Sim Clock time, and the counters the downlink carries on with."""

    energy_wh: float
    at: datetime
    frames_sent: int
    packets_sent: int


class OnboardStateStore:
    """The onboard state file in the Simulator's state folder; only the Simulator writes it."""

    def __init__(self, folder: Path) -> None:
        """Keep the state in `folder`, which must exist and be writable."""
        self._file = folder / STATE_FILE_NAME

    def load_or_start_full(self, now: datetime, *, full_energy_wh: float) -> OnboardState:
        """Return the saved state, or a full battery and zero counters at `now` without one."""
        try:
            saved = json.loads(self._file.read_text())
            return OnboardState(
                energy_wh=float(saved["energy_wh"]),
                at=datetime.fromisoformat(saved["at"]),
                frames_sent=int(saved["frames_sent"]),
                packets_sent=int(saved["packets_sent"]),
            )
        except FileNotFoundError:
            logger.info("No onboard state at %s; the battery starts full", self._file)
        except (ValueError, KeyError, TypeError) as error:
            logger.warning(
                "Onboard state at %s is unreadable (%s); the battery starts full", self._file, error
            )
        return OnboardState(energy_wh=full_energy_wh, at=now, frames_sent=0, packets_sent=0)

    def save(self, state: OnboardState) -> None:
        """Write the state, replacing the file in one step so a crash never leaves half of it."""
        partial = self._file.with_suffix(".partial")
        partial.write_text(
            json.dumps(
                {
                    "energy_wh": state.energy_wh,
                    "at": state.at.isoformat(),
                    "frames_sent": state.frames_sent,
                    "packets_sent": state.packets_sent,
                }
            )
        )
        partial.replace(self._file)
