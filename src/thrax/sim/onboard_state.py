"""BALKAN-2-SIM's onboard state on disk (D7): what has to survive the Simulator restarting."""

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from thrax.sim.housekeeping import OnboardMode, SafeReason
from thrax.sim.onboard.software import SoftwareState

STATE_FILE_NAME = "onboard-state.json"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OnboardState:
    """The battery's energy at a Sim Clock time, the downlink's counters, and the Onboard Software.

    `software` is what the Onboard Software was doing at `at`.
    """

    energy_wh: float
    at: datetime
    frames_sent: int
    packets_sent: int
    software: SoftwareState = field(default_factory=SoftwareState)


def _time(text: object) -> datetime | None:
    return None if text is None else datetime.fromisoformat(str(text))


def _software_from(saved: object, at: datetime) -> SoftwareState:
    """Read the Onboard Software's part; a file from before it existed starts NOMINAL at `at`."""
    if not isinstance(saved, dict):
        return SoftwareState(last_valid_command=at)
    return SoftwareState(
        mode=OnboardMode[saved["mode"]],
        safe_reason=SafeReason[saved["safe_reason"]],
        safe_since=_time(saved["safe_since"]),
        last_valid_command=_time(saved["last_valid_command"]),
        transmitter_on=bool(saved["transmitter_on"]),
        housekeeping_on=bool(saved["housekeeping_on"]),
        interval_s=int(saved["interval_s"]),
        interval_before_safe_s=int(saved["interval_before_safe_s"]),
    )


def _software_to(software: SoftwareState) -> dict[str, object]:
    return {
        "mode": software.mode.name,
        "safe_reason": software.safe_reason.name,
        "safe_since": software.safe_since.isoformat() if software.safe_since else None,
        "last_valid_command": (
            software.last_valid_command.isoformat() if software.last_valid_command else None
        ),
        "transmitter_on": software.transmitter_on,
        "housekeeping_on": software.housekeeping_on,
        "interval_s": software.interval_s,
        "interval_before_safe_s": software.interval_before_safe_s,
    }


class OnboardStateStore:
    """The onboard state file in the Simulator's state folder; only the Simulator writes it."""

    def __init__(self, folder: Path) -> None:
        """Keep the state in `folder`, which must exist and be writable."""
        self._file = folder / STATE_FILE_NAME

    def load_or_start_full(self, now: datetime, *, full_energy_wh: float) -> OnboardState:
        """Return the saved state, or a full battery and zero counters at `now` without one.

        Without one, the Onboard Software starts NOMINAL, its watchdog counting from `now`.
        """
        try:
            saved = json.loads(self._file.read_text())
            at = datetime.fromisoformat(saved["at"])
            return OnboardState(
                energy_wh=float(saved["energy_wh"]),
                at=at,
                frames_sent=int(saved["frames_sent"]),
                packets_sent=int(saved["packets_sent"]),
                software=_software_from(saved.get("software"), at),
            )
        except FileNotFoundError:
            logger.info("No onboard state at %s; the battery starts full", self._file)
        except (ValueError, KeyError, TypeError) as error:
            logger.warning(
                "Onboard state at %s is unreadable (%s); the battery starts full", self._file, error
            )
        return OnboardState(
            energy_wh=full_energy_wh,
            at=now,
            frames_sent=0,
            packets_sent=0,
            software=SoftwareState(last_valid_command=now),
        )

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
                    "software": _software_to(state.software),
                }
            )
        )
        partial.replace(self._file)
