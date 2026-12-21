"""BALKAN-2-SIM's onboard state on disk (D7): what has to survive the Simulator restarting."""

import base64
import json
import logging
import struct
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from thrax.pointing.law import AdcsMode
from thrax.sim.attitude import AttitudeState
from thrax.sim.housekeeping import (
    EARLIER_SOURCE_DATA_LENGTHS,
    SOURCE_DATA_LENGTH,
    SOURCE_DATA_LENGTH_BEFORE_ATTITUDE,
    HeaterMode,
    OnboardMode,
    SafeReason,
    ScheduleState,
    from_source_data,
    source_data,
)
from thrax.sim.onboard.payload import Bands, ImageRecord, SeenGround, WaitingImage
from thrax.sim.onboard.schedule import ScheduleEntry
from thrax.sim.onboard.software import HousekeepingDue, Report, SoftwareState
from thrax.sim.onboard.target import GroundTarget
from thrax.sim.thermal import Temperatures

STATE_FILE_NAME = "onboard-state.json"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OnboardState:
    """The battery, the attitude, the temperatures and the downlink's counters at a Sim Clock time.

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
    attitude: AttitudeState = field(default_factory=AttitudeState)
    temperatures: Temperatures = field(default_factory=Temperatures)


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


def _store_from(text: str, sample_length: int) -> tuple[HousekeepingDue, ...]:
    """Read the Onboard store, its samples `sample_length` octets of source data each."""
    if sample_length not in (SOURCE_DATA_LENGTH, *EARLIER_SOURCE_DATA_LENGTHS):
        raise ValueError(f"no Housekeeping layout has {sample_length} octets")
    packed = base64.b64decode(text, validate=True)
    size = _RECORDED_AT.size + sample_length
    if len(packed) % size:
        raise ValueError(f"the Onboard store's {len(packed)} octets aren't whole samples")
    return tuple(
        HousekeepingDue(
            from_source_data(packed[start + _RECORDED_AT.size : start + size]),
            datetime.fromtimestamp(_RECORDED_AT.unpack_from(packed, start)[0] / 1_000_000, UTC),
        )
        for start in range(0, len(packed), size)
    )


def _readable_store(text: str, sample_length: int) -> tuple[HousekeepingDue, ...]:
    """Read the Onboard store, or start it empty when it can't be read, keeping the rest.

    Samples recorded before attitude read with the attitude's fields at zero.
    """
    try:
        return _store_from(text, sample_length)
    except ValueError as error:
        logger.warning("The saved Onboard store is unreadable (%s); it starts empty", error)
        return ()


def _vector(saved: object) -> tuple[float, float, float]:
    x, y, z = (float(component) for component in saved)  # ty: ignore[not-iterable]
    return (x, y, z)


def _attitude_from(saved: object, first: AttitudeState) -> AttitudeState:
    """Read the attitude; a file from before attitude starts with `first`, the first start's."""
    if not isinstance(saved, dict):
        return first
    w, x, y, z = (float(component) for component in saved["quaternion"])
    return AttitudeState(
        quaternion=(w, x, y, z),
        body_rate_rad_s=_vector(saved["body_rate_rad_s"]),
        wheel_speed_rad_s=_vector(saved["wheel_speed_rad_s"]),
    )


def _attitude_to(attitude: AttitudeState) -> dict[str, object]:
    return {
        "quaternion": list(attitude.quaternion),
        "body_rate_rad_s": list(attitude.body_rate_rad_s),
        "wheel_speed_rad_s": list(attitude.wheel_speed_rad_s),
    }


def _temperatures_from(saved: object, first: Temperatures) -> Temperatures:
    """Read the temperatures; a file from before thermal starts with `first`, the first start's."""
    if not isinstance(saved, dict):
        return first
    return Temperatures(
        solar_array_c=float(saved["solar_array_c"]),
        structure_c=float(saved["structure_c"]),
        battery_c=float(saved["battery_c"]),
        onboard_computer_c=float(saved["onboard_computer_c"]),
    )


def _temperatures_to(temperatures: Temperatures) -> dict[str, object]:
    return {
        "solar_array_c": temperatures.solar_array_c,
        "structure_c": temperatures.structure_c,
        "battery_c": temperatures.battery_c,
        "onboard_computer_c": temperatures.onboard_computer_c,
    }


def _software_from(saved: object, at: datetime) -> SoftwareState:
    """Read the Onboard Software's part; a file from before it existed starts NOMINAL at `at`.

    A file from before the Onboard Schedule starts with it empty and ENABLED, and nothing held;
    one from before the Onboard store starts with it empty, one from before onboard time with
    the clock set true at `at`, one from before attitude in DETUMBLE, one from before thermal
    with the heater in AUTO and off, and one from before the payload with no Images.
    """
    if not isinstance(saved, dict):
        return SoftwareState(last_valid_command=at, clock_set_at=at, adcs_mode=AdcsMode.DETUMBLE)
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
        # A file from before attitude doesn't say: its samples are the shorter layout.
        store=_readable_store(
            saved.get("store", ""),
            int(saved.get("store_sample_length", SOURCE_DATA_LENGTH_BEFORE_ATTITUDE)),
        ),
        clock_set_at=_time(saved["clock_set_at"]) if "clock_set_at" in saved else at,
        clock_offset_s=float(saved.get("clock_offset_s", 0.0)),
        # A file from before attitude starts tumbling, so the ADCS starts in DETUMBLE.
        adcs_mode=AdcsMode[saved.get("adcs_mode", AdcsMode.DETUMBLE.name)],
        target=None if saved.get("target") is None else GroundTarget(**saved["target"]),
        momentum_dumping=bool(saved.get("momentum_dumping", False)),
        heater_mode=HeaterMode[saved.get("heater_mode", HeaterMode.AUTO.name)],
        heater_on=bool(saved.get("heater_on", False)),
        payload_store=tuple(_image_from(image) for image in saved.get("payload_store", [])),
        next_image_number=int(saved.get("next_image_number", 1)),
        waiting_image=_waiting_image_from(saved.get("waiting_image")),
        sband_on_since=_time(saved.get("sband_on_since")),
        downlink_queue=tuple(int(number) for number in saved.get("downlink_queue", [])),
        next_transaction=int(saved.get("next_transaction", 1)),
    )


def _waiting_image_from(saved: object) -> WaitingImage | None:
    """Read the waiting Image; a file from before an Image could wait has none."""
    if not isinstance(saved, dict):
        return None
    return WaitingImage(
        bands=Bands[saved["bands"]],
        time_tagged=bool(saved["time_tagged"]),
        since=datetime.fromisoformat(saved["since"]),
    )


def _waiting_image_to(waiting: WaitingImage | None) -> dict[str, object] | None:
    if waiting is None:
        return None
    return {
        "bands": waiting.bands.name,
        "time_tagged": waiting.time_tagged,
        "since": waiting.since.isoformat(),
    }


def _image_from(saved: dict) -> ImageRecord:
    sight = saved["sight"]
    return ImageRecord(
        number=int(saved["number"]),
        taken_at=datetime.fromisoformat(saved["taken_at"]),
        bands=Bands[saved["bands"]],
        size_bytes=int(saved["size_bytes"]),
        sight=None if sight is None else SeenGround(**sight),
        body_rate_deg_s=float(saved["body_rate_deg_s"]),
        pointing_error_deg=float(saved["pointing_error_deg"]),
        adcs_mode=AdcsMode[saved["adcs_mode"]],
        off_nadir_deg=float(saved.get("off_nadir_deg", 0.0)),
        rate_error_deg_s=float(saved.get("rate_error_deg_s", 0.0)),
    )


def _image_to(image: ImageRecord) -> dict[str, object]:
    return {
        "number": image.number,
        "taken_at": image.taken_at.isoformat(),
        "bands": image.bands.name,
        "size_bytes": image.size_bytes,
        "sight": None if image.sight is None else asdict(image.sight),
        "body_rate_deg_s": image.body_rate_deg_s,
        "pointing_error_deg": image.pointing_error_deg,
        "adcs_mode": image.adcs_mode.name,
        "off_nadir_deg": image.off_nadir_deg,
        "rate_error_deg_s": image.rate_error_deg_s,
    }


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
        "store_sample_length": SOURCE_DATA_LENGTH,
        "clock_set_at": software.clock_set_at.isoformat() if software.clock_set_at else None,
        "clock_offset_s": software.clock_offset_s,
        "adcs_mode": software.adcs_mode.name,
        "target": None if software.target is None else asdict(software.target),
        "momentum_dumping": software.momentum_dumping,
        "heater_mode": software.heater_mode.name,
        "heater_on": software.heater_on,
        "payload_store": [_image_to(image) for image in software.payload_store],
        "next_image_number": software.next_image_number,
        "waiting_image": _waiting_image_to(software.waiting_image),
        "sband_on_since": software.sband_on_since.isoformat() if software.sband_on_since else None,
        "downlink_queue": list(software.downlink_queue),
        "next_transaction": software.next_transaction,
    }


class OnboardStateStore:
    """The onboard state file in the Simulator's state folder; only the Simulator writes it."""

    def __init__(self, folder: Path) -> None:
        """Keep the state in `folder`, which must exist and be writable."""
        self._file = folder / STATE_FILE_NAME

    def start_with(self, state: OnboardState) -> None:
        """Save `state` as the first one, unless there is a file already."""
        if not self._file.exists():
            self.save(state)

    def load_or_start_full(
        self,
        now: datetime,
        *,
        full_energy_wh: float,
        first_attitude: AttitudeState,
        first_temperatures: Temperatures,
    ) -> OnboardState:
        """Return the saved state, or a full battery and zero counters at `now` without one.

        Without one, the Onboard Software starts NOMINAL, its watchdog counting from `now`. The
        attitude starts as `first_attitude`, with the ADCS in DETUMBLE, both without a saved
        state and with one from before attitude. The temperatures start as `first_temperatures`
        without a saved state and with one from before thermal.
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
                attitude=_attitude_from(saved.get("attitude"), first_attitude),
                temperatures=_temperatures_from(saved.get("temperatures"), first_temperatures),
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
            software=SoftwareState(
                last_valid_command=now, clock_set_at=now, adcs_mode=AdcsMode.DETUMBLE
            ),
            attitude=first_attitude,
            temperatures=first_temperatures,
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
                    "attitude": _attitude_to(state.attitude),
                    "temperatures": _temperatures_to(state.temperatures),
                }
            )
        )
        partial.replace(self._file)
