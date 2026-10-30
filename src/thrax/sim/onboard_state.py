"""BALKAN-2-SIM's onboard state on disk (D7): what has to survive the Simulator restarting."""

import base64
import json
import logging
import struct
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from thrax.sim.housekeeping import (
    SOURCE_DATA_LENGTH,
    OnboardMode,
    SafeReason,
    ScheduleState,
    from_source_data,
    source_data,
)
from thrax.sim.onboard.schedule import ScheduleEntry
from thrax.sim.onboard.software import HousekeepingDue, Report, SoftwareState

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
    """Every Frame sent, on either virtual channel: the master channel's count."""
    packets_sent: int
    dump_frames_sent: int = 0
    """The Frames sent on the dump channel; the rest went on the live channel."""
    software: SoftwareState = field(default_factory=SoftwareState)


def _time(text: object) -> datetime | None:
    return None if text is None else datetime.fromisoformat(str(text))


def _entry_from(saved: dict) -> ScheduleEntry:
    return ScheduleEntry(
        # A file from before onboard time named it "release_utc"; the two were the same then.
        release_time=datetime.fromisoformat(saved.get("release_time", saved.get("release_utc"))),
        packet=bytes.fromhex(saved["packet"]),
    )


def _report_from(saved: dict) -> Report:
    return Report(
        service=int(saved["service"]),
        subtype=int(saved["subtype"]),
        source_data=bytes.fromhex(saved["source_data"]),
        # A file from before onboard time named it "utc"; the two were the same then.
        onboard_time=datetime.fromisoformat(saved.get("onboard_time", saved.get("utc"))),
    )


_RECORDED_AT = struct.Struct(">q")
"""A recorded sample's time, in microseconds since the Unix epoch, before its source data."""


def _store_to(store: tuple[HousekeepingDue, ...]) -> str:
    """Pack the Onboard store into one base64 field: a week of samples is about 0.7 MB."""
    return base64.b64encode(
        b"".join(
            _RECORDED_AT.pack(round(recorded.onboard_time.timestamp() * 1_000_000))
            + source_data(recorded.sample)
            for recorded in store
        )
    ).decode("ascii")


def _store_from(text: str) -> tuple[HousekeepingDue, ...]:
    packed = base64.b64decode(text, validate=True)
    size = _RECORDED_AT.size + SOURCE_DATA_LENGTH
    if len(packed) % size:
        raise ValueError(f"the Onboard store's {len(packed)} octets aren't whole samples")
    return tuple(
        HousekeepingDue(
            from_source_data(packed[start + _RECORDED_AT.size : start + size]),
            datetime.fromtimestamp(_RECORDED_AT.unpack_from(packed, start)[0] / 1_000_000, UTC),
        )
        for start in range(0, len(packed), size)
    )


def _readable_store(text: str) -> tuple[HousekeepingDue, ...]:
    """Read the Onboard store, or start it empty when its layout changed, keeping the rest."""
    try:
        return _store_from(text)
    except ValueError as error:
        logger.warning("The saved Onboard store is unreadable (%s); it starts empty", error)
        return ()


def _software_from(saved: object, at: datetime) -> SoftwareState:
    """Read the Onboard Software's part; a file from before it existed starts NOMINAL at `at`.

    A file from before the Onboard Schedule starts with it empty and ENABLED, and nothing held;
    one from before the Onboard store starts with it empty, and one from before onboard time with
    the clock set true at `at`.
    """
    if not isinstance(saved, dict):
        return SoftwareState(last_valid_command=at, clock_set_at=at)
    return SoftwareState(
        mode=OnboardMode[saved["mode"]],
        safe_reason=SafeReason[saved["safe_reason"]],
        safe_since=_time(saved["safe_since"]),
        last_valid_command=_time(saved["last_valid_command"]),
        transmitter_on=bool(saved["transmitter_on"]),
        housekeeping_on=bool(saved["housekeeping_on"]),
        interval_s=int(saved["interval_s"]),
        interval_before_safe_s=int(saved["interval_before_safe_s"]),
        schedule=tuple(_entry_from(entry) for entry in saved.get("schedule", [])),
        schedule_state=ScheduleState[saved.get("schedule_state", ScheduleState.ENABLED.name)],
        held_reports=tuple(_report_from(report) for report in saved.get("held_reports", [])),
        store=_readable_store(saved.get("store", "")),
        clock_set_at=_time(saved["clock_set_at"]) if "clock_set_at" in saved else at,
        clock_offset_s=float(saved.get("clock_offset_s", 0.0)),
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
        "schedule": [
            {"release_time": entry.release_time.isoformat(), "packet": entry.packet.hex()}
            for entry in software.schedule
        ],
        "schedule_state": software.schedule_state.name,
        "held_reports": [
            {
                "service": report.service,
                "subtype": report.subtype,
                "source_data": report.source_data.hex(),
                "onboard_time": report.onboard_time.isoformat(),
            }
            for report in software.held_reports
        ],
        "store": _store_to(software.store),
        "clock_set_at": software.clock_set_at.isoformat() if software.clock_set_at else None,
        "clock_offset_s": software.clock_offset_s,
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
                dump_frames_sent=int(saved.get("dump_frames_sent", 0)),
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
            software=SoftwareState(last_valid_command=now, clock_set_at=now),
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
                    "dump_frames_sent": state.dump_frames_sent,
                    "software": _software_to(state.software),
                }
            )
        )
        partial.replace(self._file)
