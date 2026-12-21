"""The Onboard Software: it runs each Command that reaches BALKAN-2-SIM, and says what goes down."""

import logging
import math
import struct
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import IntEnum
from typing import Protocol

from thrax.pointing.law import AdcsMode
from thrax.sim.ccsds import SPACECRAFT_ID, pus_tm_packet
from thrax.sim.housekeeping import (
    HeaterMode,
    HeaterState,
    Housekeeping,
    ImagerState,
    OnboardMode,
    SafeReason,
    ScheduleState,
    TransmitterState,
    from_source_data,
    housekeeping_packet,
    source_data,
)
from thrax.sim.onboard.adcs import (
    AdcsCommand,
    AdcsFigures,
    AttitudeReadings,
    along_track_error_rad,
    commanded_rate_rad_s,
    decide,
    pointing_error_rad,
    sun_angle_rad,
)
from thrax.sim.onboard.cfdp import NotADirective, Transfer, received
from thrax.sim.onboard.payload import (
    AT_ONCE,
    CAPTURE_REPORT,
    CAPTURE_S,
    FILE_LIST_REPORT,
    IMG_CAPTURE_FUNCTION,
    PAYLOAD_DELETE_FUNCTION,
    PAYLOAD_LIST_FUNCTION,
    PAYLOAD_SERVICE,
    STEADY_WITHIN_DEG_S,
    TURN_BEFORE,
    TURNED_WITHIN_RAD,
    WAITS_AT_MOST,
    Bands,
    CaptureUnderWay,
    ImageRecord,
    ImagerFigures,
    SeenGround,
    Sight,
    WaitingImage,
    body_rate_deg_s,
    capture_report,
    file_list_reports,
    file_name,
    off_nadir_deg,
    rate_error_deg_s,
)
from thrax.sim.onboard.schedule import (
    CAPACITY,
    DELETE_BY_REQUEST_ID,
    DISABLE_SCHEDULE,
    ENABLE_SCHEDULE,
    INSERT,
    SCHEDULING_SERVICE,
    SUMMARY_REPORT,
    SUMMARY_REPORT_ALL,
    MalformedInsert,
    ScheduleEntry,
    decode_insert,
    summary_report,
)
from thrax.sim.onboard.store import (
    BY_TIME_RANGE_RETRIEVAL,
    DELETE_UP_TO,
    RECORD_EVERY_S,
    STORAGE_SERVICE,
    STORE_CAPACITY,
    MalformedSpan,
    decode_span,
    decode_up_to,
)
from thrax.sim.onboard.target import GroundTarget, NavigationReadings, TargetSight, target_sight
from thrax.sim.onboard.telecommand import (
    COMMAND_APID,
    DroppedFrame,
    GroundPdu,
    Telecommand,
    decode_tc_packet,
    decode_uplink_frame,
)

OUTBOX_SIZE = 256
"""Reports waiting to go down, while the transmitter is off as well as between Frames."""

HELD_REPORTS_SIZE = 64
"""Reports from Onboard Schedule entries, held until a Command shows a station is listening.

Every insert is such a Command, so a full schedule's runs (16 entries, 3 reports at most each)
never fill it; the bound is there in case that changes.
"""

VERIFICATION_SERVICE = 1
ACCEPTANCE_SUCCESS = 1
ACCEPTANCE_FAILURE = 2
START_FAILURE = 4
COMPLETION_SUCCESS = 7
TEST_SERVICE = 17
PING = 1
PING_REPLY = 2
FUNCTION_MANAGEMENT_SERVICE = 8
PERFORM_FUNCTION = 1
SET_MODE_FUNCTION = 1
TX_ON_FUNCTION = 2
TX_OFF_FUNCTION = 3
ADCS_MODE_FUNCTION = 4
HEATER_FUNCTION = 5
SBAND_FUNCTION = 9
FS_DOWNLINK_FUNCTION = 10
ADCS_TARGET_FUNCTION = 11
MICRODEGREES = 1e-6
"""`ADCS_TARGET`'s latitude and longitude go up as signed micro-degrees: about 0.1 m."""
_TARGET_ARGUMENTS = struct.Struct(">ii")
DOWNLINK_QUEUE_SIZE = 16
"""FS_DOWNLINKs that may wait onboard behind the one under way."""
TIME_SERVICE = 9
SET_ONBOARD_TIME = 128
"""A Thrax-defined subtype, the first mission-specific one: PUS-C has no set-time Command."""
HOUSEKEEPING_SERVICE = 3
HOUSEKEEPING_ON = 5
HOUSEKEEPING_OFF = 6
HOUSEKEEPING_INTERVAL = 31
HOUSEKEEPING_STRUCTURE = 1
INTERVAL_RANGE_S = range(1, 61)

SAFE_MODE_INTERVAL_S = 10
"""Housekeeping's interval in safe mode, to save power and downlink."""

RPM_PER_RAD_S = 60 / (2 * math.pi)

_TM_HEADERS_LENGTH = 6 + 13 + 2
"""The primary and PUS-C secondary headers and the CRC around a TM packet's source data."""

logger = logging.getLogger(__name__)


class Readings(AttitudeReadings, NavigationReadings, Protocol):
    """What the sensors read, as the Onboard Software sees them: it can't reach further."""

    @property
    def state_of_charge_pct(self) -> float:
        """The State of charge, in %."""
        ...

    @property
    def battery_voltage_v(self) -> float:
        """The battery's voltage."""
        ...

    @property
    def battery_current_a(self) -> float:
        """The battery's current, positive while charging."""
        ...

    @property
    def solar_input_w(self) -> float:
        """The power the arrays deliver."""
        ...

    @property
    def solar_array_current_a(self) -> float:
        """The panels' current."""
        ...

    @property
    def bus_load_w(self) -> float:
        """The whole bus load."""
        ...

    @property
    def battery_temperature_c(self) -> float:
        """The battery's temperature."""
        ...

    @property
    def onboard_computer_temperature_c(self) -> float:
        """The onboard computer's temperature."""
        ...

    @property
    def solar_array_temperature_c(self) -> float:
        """The solar array's temperature."""
        ...

    @property
    def structure_temperature_c(self) -> float:
        """The structure's temperature."""
        ...

    @property
    def onboard_computer_load_w(self) -> float:
        """The onboard computer's draw."""
        ...

    @property
    def adcs_load_w(self) -> float:
        """The ADCS's draw, its wheels and magnetorquers included."""
        ...

    @property
    def uhf_radio_load_w(self) -> float:
        """The UHF radio's draw, receiving and transmitting."""
        ...

    @property
    def imager_sight(self) -> Sight | None:
        """Where the imager's axis meets the ground; None off the Earth, or without an orbit."""
        ...

    @property
    def sband_load_w(self) -> float:
        """The S-band transmitter's load above its idle draw."""
        ...

    @property
    def heater_load_w(self) -> float:
        """The battery heater's draw."""
        ...


class Outgoing(Protocol):
    """A packet waiting to go down, still without its sequence count."""

    @property
    def length(self) -> int:
        """The octets the packet will take in a Frame."""
        ...

    def packet(self, sequence_count: int) -> bytes:
        """Return the packet with `sequence_count`."""
        ...


IMAGER_FUNCTIONS = frozenset(
    {IMG_CAPTURE_FUNCTION, PAYLOAD_LIST_FUNCTION, PAYLOAD_DELETE_FUNCTION, FS_DOWNLINK_FUNCTION}
)
"""What only a spacecraft with an imager answers to: its captures and its Payload Store."""


class FailureReason(IntEnum):
    """Why a Command failed, as its failure report carries it (Thrax assumption, as in XTCE)."""

    UNKNOWN_COMMAND = 1
    ARGUMENT_OUT_OF_RANGE = 2
    NOT_ALLOWED_IN_SAFE_MODE = 3
    SKIPPED_SUSPENDED = 4
    SKIPPED_DISABLED = 5
    SCHEDULE_FULL = 6
    RELEASE_TIME_PASSED = 7
    NO_SUCH_ENTRY = 8
    TIME_TAGGED_AGAIN = 9
    SPAN_REVERSED = 10
    NOTHING_RECORDED = 11
    IMAGER_BUSY = 12
    PAYLOAD_STORE_FULL = 13
    NO_SUCH_IMAGE = 14
    DOWNLINK_QUEUE_FULL = 15
    IN_FILE_DOWNLINK = 16


class CommandRefused(Exception):
    """A Command the Onboard Software won't run; its acceptance failure report gives why."""

    def __init__(self, reason: FailureReason) -> None:
        """Refuse a Command for `reason`."""
        super().__init__(reason.name)
        self.reason = reason


@dataclass(frozen=True)
class SafeModeFigures:
    """What the Onboard Software enters safe mode by, from the spacecraft model file."""

    low_state_of_charge_pct: float
    """Below this, it enters safe mode."""
    watchdog: timedelta
    """This long without a valid Command, it enters safe mode."""


class SbandSwitch(IntEnum):
    """SBAND_TX's argument."""

    ON = 1
    OFF = 2


@dataclass(frozen=True)
class SbandFigures:
    """What the Onboard Software knows of the S-band transmitter, from the spacecraft model file."""

    timeout: timedelta
    """How long it stays on before switching itself off."""


@dataclass(frozen=True)
class ThermostatFigures:
    """Where the thermostat switches the battery heater in AUTO, from the spacecraft model file."""

    on_below_c: float
    off_above_c: float


@dataclass(frozen=True)
class Report:
    """A TM packet waiting to go down, still without its sequence count."""

    service: int
    subtype: int
    source_data: bytes
    onboard_time: datetime
    """When it was made, by the onboard clock: the time its packet carries."""

    @property
    def length(self) -> int:
        """The octets the packet will take in a Frame."""
        return _TM_HEADERS_LENGTH + len(self.source_data)

    def packet(self, sequence_count: int) -> bytes:
        """Return the packet; its message type counter is its sequence count, as Housekeeping's."""
        return pus_tm_packet(
            COMMAND_APID,
            sequence_count,
            service=self.service,
            subtype=self.subtype,
            message_counter=sequence_count,
            utc=self.onboard_time,
            source_data=self.source_data,
        )


@dataclass(frozen=True)
class HousekeepingDue:
    """A Housekeeping sample waiting to go down, live or from the Onboard store.

    Its packet counter is its own sequence count, taken when it goes down.
    """

    sample: Housekeeping
    onboard_time: datetime
    """When it was sampled, by the onboard clock: the time its packet carries."""

    @property
    def length(self) -> int:
        """The octets the packet will take in a Frame."""
        return len(self.packet(0))

    def packet(self, sequence_count: int) -> bytes:
        """Return the Housekeeping packet with `sequence_count`, which it also reports as sent."""
        return housekeeping_packet(
            replace(self.sample, packets_sent=sequence_count),
            sequence_count=sequence_count,
            utc=self.onboard_time,
        )


@dataclass(frozen=True)
class SoftwareState:
    """The Onboard Software's state that must survive a restart (D7)."""

    mode: OnboardMode = OnboardMode.NOMINAL
    safe_reason: SafeReason = SafeReason.NONE
    safe_since: datetime | None = None
    last_valid_command: datetime | None = None
    """When the last Command passed acceptance; the ground-contact watchdog counts from it."""
    transmitter_on: bool = True
    housekeeping_on: bool = True
    interval_s: int = 1
    interval_before_safe_s: int = 1
    """The interval safe mode replaced, which NOMINAL restores."""
    schedule: tuple[ScheduleEntry, ...] = ()
    """The Onboard Schedule's entries still to run, soonest first."""
    schedule_state: ScheduleState = ScheduleState.ENABLED
    held_reports: tuple[Report, ...] = ()
    """What entries reported when they ran, oldest first, waiting for the next ground Command."""
    store: tuple[HousekeepingDue, ...] = ()
    """The Onboard store: one sample a minute, oldest first, up to `STORE_CAPACITY`."""
    clock_set_at: datetime | None = None
    """When, by the Sim Clock, the onboard clock was last set; None, as in tests, never drifts."""
    clock_offset_s: float = 0.0
    """How far the onboard clock was ahead of the Sim Clock when it was last set."""
    adcs_mode: AdcsMode = AdcsMode.SUN
    target: GroundTarget | None = None
    """Where `ADCS_TARGET` last pointed the imager; TARGET's point."""
    momentum_dumping: bool = False
    """Whether the magnetorquers are dumping the wheels' momentum."""
    wheel_unanswered_s: tuple[int, int, int] = (0, 0, 0)
    """Seconds each wheel has been commanded to turn but stayed stopped."""
    heater_mode: HeaterMode = HeaterMode.AUTO
    heater_on: bool = False
    sband_on_since: datetime | None = None
    """When the S-band transmitter was switched on; None while it is off."""
    downlink_queue: tuple[int, ...] = ()
    """The Images FS_DOWNLINK asked for that haven't started, oldest first."""
    next_transaction: int = 1
    """The next File Downlink's CFDP transaction number, never reused."""
    payload_store: tuple[ImageRecord, ...] = ()
    """The Images onboard, oldest first."""
    next_image_number: int = 1
    waiting_image: WaitingImage | None = None
    """The IMG_CAPTURE accepted whose scene hasn't started."""


class OnboardSoftware:
    """Runs each Command that arrives, samples Housekeeping, and holds what waits to go down.

    Every Command gets a PUS 1 acceptance report and, once it has run, a completion report, whatever
    its acknowledgement flags say. A Frame that can't be trusted is dropped with no report at all.
    The physics follows the switches it sets, `platform_draw_safe`, `transmitter_on` and
    `heater_on`, and the ADCS's actuator commands, `adcs_command`.
    """

    def __init__(
        self,
        *,
        live_mission_start: datetime,
        transmit_power_dbm: float,
        safe_mode: SafeModeFigures,
        clock_drift_s_per_day: float,
        adcs: AdcsFigures,
        thermostat: ThermostatFigures,
        imager: ImagerFigures | None,
        sband: SbandFigures,
        state: SoftwareState | None = None,
        spacecraft_id: int = SPACECRAFT_ID,
    ) -> None:
        """Start from `state` (a fresh spacecraft without one) with nothing waiting.

        Housekeeping's uptime counts from `live_mission_start`. The onboard clock gains
        `clock_drift_s_per_day` seconds a day from when it was last set. A Command Frame that
        isn't for `spacecraft_id` is dropped unread. With no `imager` every imager Command is an
        unknown one.
        """
        self._spacecraft_id = spacecraft_id
        self._live_mission_start = live_mission_start
        self._clock_drift_s_per_day = clock_drift_s_per_day
        self._transmit_power_dbm = transmit_power_dbm
        self._safe_mode = safe_mode
        self._adcs = adcs
        self._thermostat = thermostat
        self._imager = imager
        self._sband = sband
        self._adcs_command = AdcsCommand()
        self._state = state or SoftwareState()
        self._outbox: deque[Report] = deque()
        self._housekeeping: HousekeepingDue | None = None
        # TX OFF's completion report: the transmitter stays on until it has gone down.
        self._last_before_off: Report | None = None
        # While an entry runs, its reports are held instead of sent.
        self._holding = False
        # The running Dump's packets still to go down, oldest first.
        self._dumping: deque[HousekeepingDue] = deque()
        # The File Downlink under way. A restart loses it; the ground's transfer then stalls.
        self._transfer: Transfer | None = None
        # A restart loses the scene being taken, as a real imager loses one cut off by a reset.
        self._under_way: CaptureUnderWay | None = None

    @property
    def state(self) -> SoftwareState:
        """The state to save."""
        return self._state

    @property
    def adcs_figures(self) -> AdcsFigures:
        """What the ADCS knows of the hardware, including when it dumps momentum."""
        return self._adcs

    @property
    def adcs_command(self) -> AdcsCommand:
        """The wheel torques and dipoles the ADCS gave on the last tick, held until the next."""
        return self._adcs_command

    @property
    def platform_draw_safe(self) -> bool:
        """Whether the platform runs at its safe mode draw."""
        return self._state.mode is OnboardMode.SAFE

    @property
    def heater_on(self) -> bool:
        """Whether the battery heater is on."""
        return self._state.heater_on

    @property
    def sband_on(self) -> bool:
        """Whether the S-band transmitter is on, drawing its power."""
        return self._state.sband_on_since is not None

    @property
    def payload_used_bytes(self) -> int:
        """The Payload Store's used space."""
        return sum(image.size_bytes for image in self._state.payload_store)

    @property
    def imager_capturing(self) -> bool:
        """Whether the imager is taking a scene, and drawing its imaging power."""
        return self._under_way is not None

    @property
    def imager_busy(self) -> bool:
        """Whether an Image waits or is being taken, so another is refused."""
        return self._under_way is not None or self._state.waiting_image is not None

    @property
    def transmitter_on(self) -> bool:
        """Whether the transmitter is on; with it off, nothing goes down.

        After TX OFF it stays on until the Frame carrying TX OFF's completion report has gone.
        """
        return self._state.transmitter_on or self._last_before_off is not None

    def sim_time_of(self, onboard_time: datetime) -> datetime:
        """The Sim Clock time at which the onboard clock reads `onboard_time`.

        The offset barely changes over the offset itself, so a second pass is exact to well under
        a microsecond.
        """
        first = onboard_time - timedelta(seconds=self.clock_offset_s(onboard_time))
        return onboard_time - timedelta(seconds=self.clock_offset_s(first))

    def onboard_time(self, utc: datetime) -> datetime:
        """The onboard clock's reading at Sim Clock `utc`: ahead by its offset at that moment."""
        return utc + timedelta(seconds=self.clock_offset_s(utc))

    def clock_offset_s(self, utc: datetime) -> float:
        """How far the onboard clock is ahead of the Sim Clock at `utc`, in seconds.

        It grows by the drift for each day since the clock was last set.
        """
        state = self._state
        if state.clock_set_at is None:
            return state.clock_offset_s
        days = (utc - state.clock_set_at).total_seconds() / 86_400
        return state.clock_offset_s + days * self._clock_drift_s_per_day

    def jump_clock(self, utc: datetime, seconds: float) -> None:
        """Jump the onboard clock by `seconds` at `utc`, as a hardware fault does; it drifts on."""
        self._state = replace(
            self._state,
            clock_set_at=utc,
            clock_offset_s=self.clock_offset_s(utc) + seconds,
        )

    def tick(self, utc: datetime, readings: Readings) -> None:
        """Take the sensors' readings at `utc`, once a second, and sample Housekeeping when due.

        The ADCS decides its commands for the coming second. Housekeeping is due on each whole
        multiple of its interval. The Onboard store records a sample each whole minute, whatever
        the Mode, the transmitter or Housekeeping's switch.
        """
        self.check_safe_mode(utc, readings.state_of_charge_pct)
        self.run_due_entries(utc)
        self.run_thermostat(utc, readings.battery_temperature_c)
        self._control_attitude(utc, readings)
        self.run_imager(utc, readings)
        self._time_out_sband(utc)
        self._start_next_downlink(utc)
        second = int(utc.timestamp())
        if second % RECORD_EVERY_S == 0:
            self.record(utc, readings)
        state = self._state
        if state.housekeeping_on and second % state.interval_s == 0:
            self._housekeeping = self._sample(utc, readings)

    def run_thermostat(self, utc: datetime, battery_c: float) -> None:
        """Switch the battery heater by the battery's temperature in AUTO; in OFF it stays off.

        Between the two thresholds the heater stays as it was.
        """
        state = self._state
        on = state.heater_on
        if state.heater_mode is HeaterMode.OFF or battery_c > self._thermostat.off_above_c:
            on = False
        elif battery_c < self._thermostat.on_below_c:
            on = True
        if on is not state.heater_on:
            logger.info(
                "The battery heater went %s at %s, at %.1f °C",
                "on" if on else "off",
                utc.isoformat(),
                battery_c,
            )
            self._state = replace(state, heater_on=on)

    def _control_attitude(self, utc: datetime, readings: Readings) -> None:
        state = self._state
        commanded = self._adcs_command.wheel_torque_nm
        below = self._adcs.unresponsive_below_rad_s
        # A second counts against a wheel only if its command alone should have carried it out of
        # the stopped band within that second: a working wheel near stopped under a fine-control
        # torque can stay in the band for a while.
        strong_enough = below * self._adcs.wheel_inertia_kg_m2
        unanswered = tuple(
            count + 1 if abs(torque) > strong_enough and abs(speed) < below else 0
            for count, torque, speed in zip(
                state.wheel_unanswered_s, commanded, readings.wheel_speed_rad_s, strict=True
            )
        )
        unresponsive = tuple(count >= self._adcs.unresponsive_after_s for count in unanswered)
        decision = decide(
            state.adcs_mode,
            state.momentum_dumping,
            readings,
            self._adcs,
            (unresponsive[0], unresponsive[1], unresponsive[2]),
            self._target_sight(readings),
            along_track=self.holds_along_track(utc),
        )
        state = replace(state, wheel_unanswered_s=(unanswered[0], unanswered[1], unanswered[2]))
        if decision.mode is not state.adcs_mode:
            logger.info(
                "The ADCS went from %s to %s at %s",
                state.adcs_mode.name,
                decision.mode.name,
                utc.isoformat(),
            )
        self._state = replace(state, adcs_mode=decision.mode, momentum_dumping=decision.dumping)
        self._adcs_command = decision.command

    def _start_next_downlink(self, utc: datetime) -> None:
        """Start the oldest waiting File Downlink once none is under way."""
        state = self._state
        if self._transfer is not None or not state.downlink_queue:
            return
        number, *rest = state.downlink_queue
        image = next((each for each in state.payload_store if each.number == number), None)
        self._state = replace(
            state, downlink_queue=tuple(rest), next_transaction=state.next_transaction + 1
        )
        if image is None:
            return
        self._transfer = Transfer(
            state.next_transaction,
            number,
            file_name(number, image.bands),
            image.size_bytes,
            started_at=utc,
        )

    def take_sband_pdus(self, most: int, utc: datetime) -> list[bytes]:
        """Remove and return up to `most` CFDP PDUs to go down at `utc`; none with S-band off."""
        transfer = self._transfer
        if transfer is None or not self.sband_on:
            return []
        pdus = transfer.take(most, utc)
        if transfer.done:
            logger.info(
                "File Downlink of Image %d %s",
                transfer.number,
                "cancelled" if transfer.cancelled else "finished",
            )
            self._transfer = None
        return pdus

    def in_file_downlink(self, number: int) -> bool:
        """Whether Image `number` is being sent, or waits to be."""
        transfer = self._transfer
        return (transfer is not None and transfer.number == number) or (
            number in self._state.downlink_queue
        )

    def _time_out_sband(self, utc: datetime) -> None:
        """Switch the S-band transmitter off once it has been on for its timeout."""
        since = self._state.sband_on_since
        if since is not None and utc - since >= self._sband.timeout:
            logger.info("The S-band transmitter timed out at %s", utc.isoformat())
            self._state = replace(self._state, sband_on_since=None)

    def _target_sight(self, readings: Readings) -> TargetSight | None:
        """The line of sight to TARGET's point; None in any other mode, or below its horizon."""
        state = self._state
        if state.adcs_mode is not AdcsMode.TARGET or state.target is None:
            return None
        return target_sight(state.target, readings)

    def _pointing_error_deg(self, readings: Readings) -> float:
        error = pointing_error_rad(self._state.adcs_mode, readings, self._target_sight(readings))
        return math.degrees(error)

    def holds_along_track(self, utc: datetime) -> bool:
        """Whether NADIR holds the imager's line across the travel at `utc` instead of the Sun.

        It does for an Image: while one waits or is being taken, and while the Onboard Schedule
        will run an IMG_CAPTURE soon.
        """
        state = self._state
        if state.adcs_mode is not AdcsMode.NADIR:
            return False
        if self.imager_busy:
            return True
        soon = self.onboard_time(utc) + TURN_BEFORE
        return state.schedule_state is ScheduleState.ENABLED and any(
            entry.release_time <= soon and _is_capture(entry) for entry in state.schedule
        )

    def _ready_for(self, waiting: WaitingImage, utc: datetime, readings: Readings) -> bool:
        """Whether the waiting Image's scene can start: only NADIR turns for one."""
        turned = (
            along_track_error_rad(readings) <= TURNED_WITHIN_RAD
            and self._rate_error_deg_s(utc, readings) <= STEADY_WITHIN_DEG_S
        )
        return (
            self._state.adcs_mode is not AdcsMode.NADIR
            or turned
            or utc - waiting.since >= WAITS_AT_MOST
        )

    def _rate_error_deg_s(self, utc: datetime, readings: Readings) -> float:
        commanded = commanded_rate_rad_s(
            self._state.adcs_mode,
            readings,
            self._target_sight(readings),
            along_track=self.holds_along_track(utc),
        )
        return rate_error_deg_s(readings.body_rate_rad_s, commanded)

    def run_imager(self, utc: datetime, readings: Readings) -> None:
        """Start the waiting Image with this second's readings, and store a finished one.

        The Image is reported once the scene is finished, timed at its start.
        """
        state = self._state
        waiting = state.waiting_image
        if (
            waiting is not None
            and self._under_way is None
            and self._ready_for(waiting, utc, readings)
        ):
            assert self._imager is not None
            sight = readings.imager_sight
            record = ImageRecord(
                number=state.next_image_number,
                taken_at=self.onboard_time(utc),
                bands=waiting.bands,
                size_bytes=self._imager.image_bytes(waiting.bands),
                sight=None if sight is None else SeenGround.of(sight),
                body_rate_deg_s=body_rate_deg_s(readings.body_rate_rad_s),
                pointing_error_deg=self._pointing_error_deg(readings),
                adcs_mode=state.adcs_mode,
                off_nadir_deg=off_nadir_deg(readings.nadir_direction),
                rate_error_deg_s=self._rate_error_deg_s(utc, readings),
            )
            self._state = replace(
                state, next_image_number=state.next_image_number + 1, waiting_image=None
            )
            self._under_way = CaptureUnderWay(
                record,
                ends_at=utc + timedelta(seconds=CAPTURE_S),
                send_report=not waiting.time_tagged,
                # The Pass that brought the Command may have ended while the Image waited.
                hold_report=waiting.time_tagged or utc - waiting.since > AT_ONCE,
            )
        under_way = self._under_way
        if under_way is not None and utc >= under_way.ends_at:
            record = under_way.record
            self._under_way = None
            self._state = replace(self._state, payload_store=(*self._state.payload_store, record))
            report = Report(
                PAYLOAD_SERVICE, CAPTURE_REPORT, capture_report(record), record.taken_at
            )
            if under_way.send_report:
                self._send(report)
            if under_way.hold_report:
                self._hold(report)

    def settle_attitude(self) -> None:
        """Take a detumble as finished and no dump running, as the catch-up settles them."""
        mode = self._state.adcs_mode
        self._state = replace(
            self._state,
            adcs_mode=AdcsMode.SUN if mode is AdcsMode.DETUMBLE else mode,
            momentum_dumping=False,
        )
        self._adcs_command = AdcsCommand()

    def _sample(self, utc: datetime, readings: Readings) -> HousekeepingDue:
        state = self._state
        return HousekeepingDue(
            Housekeeping(
                state_of_charge_pct=readings.state_of_charge_pct,
                battery_voltage_v=readings.battery_voltage_v,
                battery_current_a=readings.battery_current_a,
                solar_input_w=readings.solar_input_w,
                solar_array_current_a=readings.solar_array_current_a,
                bus_load_w=readings.bus_load_w,
                mode=state.mode,
                uptime_s=int((utc - self._live_mission_start).total_seconds()),
                transmitter=TransmitterState.ON if state.transmitter_on else TransmitterState.OFF,
                transmit_power_dbm=self._transmit_power_dbm,
                packets_sent=0,
                safe_reason=state.safe_reason,
                safe_since=state.safe_since,
                interval_s=state.interval_s,
                schedule_state=state.schedule_state,
                store_count=len(state.store),
                adcs_mode=state.adcs_mode,
                quaternion=readings.quaternion,
                body_rate_deg_s=(
                    math.degrees(readings.body_rate_rad_s[0]),
                    math.degrees(readings.body_rate_rad_s[1]),
                    math.degrees(readings.body_rate_rad_s[2]),
                ),
                wheel_speed_rpm=(
                    readings.wheel_speed_rad_s[0] * RPM_PER_RAD_S,
                    readings.wheel_speed_rad_s[1] * RPM_PER_RAD_S,
                    readings.wheel_speed_rad_s[2] * RPM_PER_RAD_S,
                ),
                pointing_error_deg=self._pointing_error_deg(readings),
                sun_angle_deg=math.degrees(sun_angle_rad(readings)),
                onboard_computer_load_w=readings.onboard_computer_load_w,
                adcs_load_w=readings.adcs_load_w,
                uhf_radio_load_w=readings.uhf_radio_load_w,
                heater_load_w=readings.heater_load_w,
                battery_temperature_c=readings.battery_temperature_c,
                onboard_computer_temperature_c=readings.onboard_computer_temperature_c,
                solar_array_temperature_c=readings.solar_array_temperature_c,
                structure_temperature_c=readings.structure_temperature_c,
                heater_mode=state.heater_mode,
                heater=HeaterState.ON if state.heater_on else HeaterState.OFF,
                imager=ImagerState.CAPTURING if self._under_way else ImagerState.IDLE,
                payload_used_mb=self.payload_used_bytes // 1_000_000,
                payload_fill_pct=0
                if self._imager is None
                else 100 * self.payload_used_bytes / self._imager.store_bytes,
                payload_files=len(state.payload_store),
                sband_transmitter=TransmitterState.ON
                if state.sband_on_since is not None
                else TransmitterState.OFF,
                sband_load_w=readings.sband_load_w,
                downlink_queue=len(state.downlink_queue),
            ),
            self.onboard_time(utc),
        )

    def record(self, utc: datetime, readings: Readings) -> None:
        """Record a Housekeeping sample of `readings` at `utc` in the Onboard store."""
        sample = self._sample(utc, readings)
        # Kept at the resolution it goes down at, so the store saves and loads unchanged.
        recorded = replace(sample, sample=from_source_data(source_data(sample.sample)))
        kept = self._state.store[-(STORE_CAPACITY - 1) :]
        self._state = replace(self._state, store=(*kept, recorded))

    def take_dumped(self, room: int, *, most: int) -> list[HousekeepingDue]:
        """Remove and return the running Dump's next packets, up to `most` that fit in `room`."""
        taken: list[HousekeepingDue] = []
        while self._dumping and len(taken) < most and self._dumping[0].length <= room:
            sample = self._dumping.popleft()
            room -= sample.length
            taken.append(sample)
        return taken

    def take_packets(self, room: int) -> list[Outgoing]:
        """Remove and return what goes down next in `room` octets: Housekeeping, then reports."""
        taken: list[Outgoing] = []
        if self._housekeeping is not None and self._housekeeping.length <= room:
            taken.append(self._housekeeping)
            room -= self._housekeeping.length
            self._housekeeping = None
        reports = self.take_reports(room)
        if any(report is self._last_before_off for report in reports):
            self._last_before_off = None
        return taken + reports

    def receive(self, frame: bytes, utc: datetime) -> None:
        """Take one TC Frame that reached the spacecraft at `utc`, and run its Command.

        A CFDP PDU goes to the File Downlink under way instead, with no reports.
        """
        try:
            command = decode_uplink_frame(frame, self._spacecraft_id)
        except DroppedFrame as reason:
            logger.info("Dropped an uplink Frame: %s", reason)
            return
        if isinstance(command, GroundPdu):
            self._hear_ground(command.pdu)
            return
        try:
            run = self._accept(command, utc)
        except CommandRefused as refusal:
            self._report(ACCEPTANCE_FAILURE, command.request_id + bytes([refusal.reason]), utc)
            return
        self._report(ACCEPTANCE_SUCCESS, command.request_id, utc)
        self._state = replace(self._state, last_valid_command=utc)
        was_on = self._state.transmitter_on
        run(utc)
        completion = self._report(COMPLETION_SUCCESS, command.request_id, utc)
        if was_on and not self._state.transmitter_on:
            self._last_before_off = completion
        self._release_held_reports()

    def _hear_ground(self, pdu: bytes) -> None:
        try:
            heard = received(pdu)
        except NotADirective as reason:
            logger.info("Dropped a CFDP PDU from the ground: %s", reason)
            return
        transfer = self._transfer
        if transfer is not None and heard.transaction == transfer.transaction:
            transfer.hear(heard)

    def run_due_entries(self, utc: datetime) -> None:
        """Run, in time order, every Onboard Schedule entry whose release time has come by `utc`.

        Release times are onboard times, so a clock that runs fast runs entries early by its
        offset. Each runs when the onboard clock reads its release time, its reports timed so,
        through the same checks as a Command from the ground,
        and its reports are held for the next ground Command. A run isn't ground contact, so the
        watchdog doesn't hear of it. While the schedule is disabled or suspended, an entry that
        falls due is skipped instead, and its skip report says why.
        """
        while (
            self._state.schedule and self.sim_time_of(self._state.schedule[0].release_time) <= utc
        ):
            entry, *rest = self._state.schedule
            self._state = replace(self._state, schedule=tuple(rest))
            self._holding = True
            try:
                self._run_entry(entry)
            finally:
                self._holding = False

    def _run_entry(self, entry: ScheduleEntry) -> None:
        at = self.sim_time_of(entry.release_time)
        command = decode_tc_packet(entry.packet)
        skipped = {
            ScheduleState.SUSPENDED: FailureReason.SKIPPED_SUSPENDED,
            ScheduleState.DISABLED: FailureReason.SKIPPED_DISABLED,
        }.get(self._state.schedule_state)
        if skipped is not None:
            self._report(START_FAILURE, command.request_id + bytes([skipped]), at)
            return
        try:
            run = self._accept(command, at)
        except CommandRefused as refusal:
            self._report(ACCEPTANCE_FAILURE, command.request_id + bytes([refusal.reason]), at)
            return
        self._report(ACCEPTANCE_SUCCESS, command.request_id, at)
        run(at)
        self._report(COMPLETION_SUCCESS, command.request_id, at)

    def _release_held_reports(self) -> None:
        held = self._state.held_reports
        self._state = replace(self._state, held_reports=())
        for report in held:
            self._send(report)

    def check_safe_mode(self, utc: datetime, state_of_charge_pct: float) -> None:
        """Enter safe mode if the watchdog has run out or the State of charge is too low.

        The watchdog's entry is timed when it ran out, which may be before `utc` when this is
        called less often than once a second, as in the catch-up.
        """
        state = self._state
        if state.mode is OnboardMode.SAFE:
            return
        if state.last_valid_command is not None:
            runs_out = state.last_valid_command + self._safe_mode.watchdog
            if utc >= runs_out:
                self.enter_safe_mode(SafeReason.WATCHDOG, runs_out)
                return
        if state_of_charge_pct < self._safe_mode.low_state_of_charge_pct:
            self.enter_safe_mode(SafeReason.LOW_CHARGE, utc)

    def enter_safe_mode(self, reason: SafeReason, utc: datetime) -> None:
        """Enter safe mode for `reason`, with the ADCS in SUN; already in it, nothing changes."""
        state = self._state
        if state.mode is OnboardMode.SAFE:
            return
        self._state = replace(
            state,
            mode=OnboardMode.SAFE,
            adcs_mode=AdcsMode.SUN,
            heater_mode=HeaterMode.AUTO,
            safe_reason=reason,
            safe_since=utc,
            transmitter_on=True,
            # Safe mode sheds the S-band transmitter's 9 W, and keeps the imager off.
            sband_on_since=None,
            waiting_image=None,
            schedule_state=ScheduleState.SUSPENDED,
            interval_before_safe_s=state.interval_s,
            interval_s=SAFE_MODE_INTERVAL_S,
        )
        logger.warning("Entered safe mode at %s: %s", utc.isoformat(), reason.name)

    def _return_to_nominal(self) -> None:
        state = self._state
        if state.mode is OnboardMode.NOMINAL:
            return
        self._state = replace(
            state,
            mode=OnboardMode.NOMINAL,
            safe_reason=SafeReason.NONE,
            safe_since=None,
            interval_s=state.interval_before_safe_s,
        )

    def _accept(self, command: Telecommand, utc: datetime) -> Callable[[datetime], None]:
        """Check `command` at `utc` and return what running it does; raises CommandRefused."""
        kind = (command.service, command.subtype)
        if kind == (SCHEDULING_SERVICE, INSERT):
            return self._accept_insert(command.application_data, utc)
        if kind == (SCHEDULING_SERVICE, ENABLE_SCHEDULE) and not command.application_data:
            self._refuse_in_safe_mode()
            return self._set(schedule_state=ScheduleState.ENABLED)
        if kind == (SCHEDULING_SERVICE, DISABLE_SCHEDULE) and not command.application_data:
            return self._set(schedule_state=ScheduleState.DISABLED)
        if kind == (SCHEDULING_SERVICE, DELETE_BY_REQUEST_ID):
            return self._accept_delete(command.application_data)
        if kind == (SCHEDULING_SERVICE, SUMMARY_REPORT_ALL):
            return lambda at: self._send(
                Report(
                    SCHEDULING_SERVICE,
                    SUMMARY_REPORT,
                    summary_report(self._state.schedule),
                    self.onboard_time(at),
                )
            )
        if kind == (STORAGE_SERVICE, BY_TIME_RANGE_RETRIEVAL):
            return self._accept_dump(command.application_data)
        if kind == (STORAGE_SERVICE, DELETE_UP_TO):
            return self._accept_delete_up_to(command.application_data)
        if kind == (TIME_SERVICE, SET_ONBOARD_TIME):
            if command.application_data:
                raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
            return self._set_clock
        if kind == (TEST_SERVICE, PING):
            return lambda utc: self._send(
                Report(TEST_SERVICE, PING_REPLY, b"", self.onboard_time(utc))
            )
        if kind == (FUNCTION_MANAGEMENT_SERVICE, PERFORM_FUNCTION):
            return self._accept_function(command.application_data)
        if command.service == HOUSEKEEPING_SERVICE:
            return self._accept_housekeeping(command.subtype, command.application_data)
        raise CommandRefused(FailureReason.UNKNOWN_COMMAND)

    def _accept_insert(self, data: bytes, utc: datetime) -> Callable[[datetime], None]:
        """Check a time-tagged Command as if it ran now, except that the Mode may change first."""
        try:
            entry = decode_insert(data)
            inner = decode_tc_packet(entry.packet)
        except (MalformedInsert, DroppedFrame) as reason:
            logger.info("Refused an insert: %s", reason)
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE) from reason
        if inner.service == SCHEDULING_SERVICE:
            raise CommandRefused(FailureReason.TIME_TAGGED_AGAIN)
        try:
            self._accept(inner, utc)
        except CommandRefused as refusal:
            if refusal.reason is not FailureReason.NOT_ALLOWED_IN_SAFE_MODE:
                raise
        if entry.release_time <= self.onboard_time(utc):
            raise CommandRefused(FailureReason.RELEASE_TIME_PASSED)
        if len(self._state.schedule) >= CAPACITY:
            raise CommandRefused(FailureReason.SCHEDULE_FULL)

        def store(_: datetime) -> None:
            entries = (*self._state.schedule, entry)
            schedule = tuple(sorted(entries, key=lambda stored: stored.release_time))
            self._state = replace(self._state, schedule=schedule)

        return store

    def _accept_delete(self, data: bytes) -> Callable[[datetime], None]:
        """Check a delete by request ID: N = 1, then the source ID, APID and sequence count."""
        if len(data) != 7 or data[0] != 1:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        apid, sequence_count = int.from_bytes(data[3:5]), int.from_bytes(data[5:7])
        kept = tuple(
            entry
            for entry in self._state.schedule
            if (entry.apid, entry.sequence_count) != (apid, sequence_count)
        )
        if len(kept) == len(self._state.schedule):
            raise CommandRefused(FailureReason.NO_SUCH_ENTRY)
        return self._set_schedule(kept)

    def _set_clock(self, utc: datetime) -> None:
        """Set the onboard clock to the Sim Clock at `utc`, which it then drifts away from again.

        It carries no time from the ground, so it is still right when released from the queue;
        a real mission sends the time and allows for the uplink's delay (Thrax assumption).
        """
        self._state = replace(self._state, clock_set_at=utc, clock_offset_s=0.0)

    def _accept_dump(self, data: bytes) -> Callable[[datetime], None]:
        """Check a Dump of a span; running it replaces whatever the last Dump hadn't sent."""
        try:
            start, end = decode_span(data)
        except MalformedSpan as reason:
            logger.info("Refused a Dump: %s", reason)
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE) from reason
        if end < start:
            raise CommandRefused(FailureReason.SPAN_REVERSED)
        packets = [sample for sample in self._state.store if start <= sample.onboard_time <= end]
        if not packets:
            raise CommandRefused(FailureReason.NOTHING_RECORDED)

        def start_dump(_: datetime) -> None:
            self._dumping = deque(packets)

        return start_dump

    def _accept_delete_up_to(self, data: bytes) -> Callable[[datetime], None]:
        """Check a delete of everything recorded up to a time, which a running Dump loses too."""
        try:
            end = decode_up_to(data)
        except MalformedSpan as reason:
            logger.info("Refused a delete from the Onboard store: %s", reason)
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE) from reason

        def delete(_: datetime) -> None:
            kept = tuple(sample for sample in self._state.store if sample.onboard_time > end)
            self._state = replace(self._state, store=kept)
            self._dumping = deque(sample for sample in self._dumping if sample.onboard_time > end)

        return delete

    def _set_schedule(self, schedule: tuple[ScheduleEntry, ...]) -> Callable[[datetime], None]:
        def run(_: datetime) -> None:
            self._state = replace(self._state, schedule=schedule)

        return run

    def _refuse_in_safe_mode(self) -> None:
        if self._state.mode is OnboardMode.SAFE:
            raise CommandRefused(FailureReason.NOT_ALLOWED_IN_SAFE_MODE)

    def _set(
        self, **changes: bool | int | ScheduleState | AdcsMode | HeaterMode
    ) -> Callable[[datetime], None]:
        def run(_: datetime) -> None:
            self._state = replace(self._state, **changes)

        return run

    def _accept_housekeeping(self, subtype: int, data: bytes) -> Callable[[datetime], None]:
        if subtype not in (HOUSEKEEPING_ON, HOUSEKEEPING_OFF, HOUSEKEEPING_INTERVAL):
            raise CommandRefused(FailureReason.UNKNOWN_COMMAND)
        if not data or data[0] != HOUSEKEEPING_STRUCTURE:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        if subtype == HOUSEKEEPING_ON:
            if len(data) != 1:
                raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
            return self._set(housekeeping_on=True)
        self._refuse_in_safe_mode()
        if subtype == HOUSEKEEPING_OFF:
            if len(data) != 1:
                raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
            return self._set(housekeeping_on=False)
        if len(data) != 3 or int.from_bytes(data[1:]) not in INTERVAL_RANGE_S:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        return self._set(interval_s=int.from_bytes(data[1:]))

    def _accept_function(self, data: bytes) -> Callable[[datetime], None]:
        if len(data) < 2:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        function, arguments = int.from_bytes(data[:2]), data[2:]
        if function == SET_MODE_FUNCTION:
            if len(arguments) != 1 or arguments[0] not in iter(OnboardMode):
                raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
            if arguments[0] == OnboardMode.SAFE:
                return lambda utc: self.enter_safe_mode(SafeReason.COMMANDED, utc)
            return lambda _: self._return_to_nominal()
        if function in (TX_ON_FUNCTION, TX_OFF_FUNCTION) and arguments:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        if function == TX_ON_FUNCTION:
            return self._set(transmitter_on=True)
        if function == TX_OFF_FUNCTION:
            self._refuse_in_safe_mode()
            return self._set(transmitter_on=False)
        if function == ADCS_MODE_FUNCTION:
            return self._accept_adcs_mode(arguments)
        if function == ADCS_TARGET_FUNCTION:
            return self._accept_adcs_target(arguments)
        if function == HEATER_FUNCTION:
            return self._accept_heater(arguments)
        if function == SBAND_FUNCTION:
            return self._accept_sband(arguments)
        if self._imager is None and function in IMAGER_FUNCTIONS:
            raise CommandRefused(FailureReason.UNKNOWN_COMMAND)
        if function == IMG_CAPTURE_FUNCTION:
            return self._accept_capture(arguments)
        if function == PAYLOAD_LIST_FUNCTION:
            if arguments:
                raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
            return self._list_payload
        if function == PAYLOAD_DELETE_FUNCTION:
            return self._accept_payload_delete(arguments)
        if function == FS_DOWNLINK_FUNCTION:
            return self._accept_downlink(arguments)
        raise CommandRefused(FailureReason.UNKNOWN_COMMAND)

    def _accept_sband(self, arguments: bytes) -> Callable[[datetime], None]:
        """Check SBAND_TX: ON waits for NOMINAL, as safe mode keeps the S-band transmitter off.

        ON while already on starts its timeout again.
        """
        if len(arguments) != 1 or arguments[0] not in iter(SbandSwitch):
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        on = arguments[0] == SbandSwitch.ON
        if on:
            self._refuse_in_safe_mode()

        def switch(utc: datetime) -> None:
            self._state = replace(self._state, sband_on_since=utc if on else None)

        return switch

    def _list_payload(self, utc: datetime) -> None:
        """Send the file list, in as many reports as it takes."""
        for part in file_list_reports(self._state.payload_store):
            self._send(Report(PAYLOAD_SERVICE, FILE_LIST_REPORT, part, self.onboard_time(utc)))

    def _accept_payload_delete(self, arguments: bytes) -> Callable[[datetime], None]:
        """Check PAYLOAD_DELETE of one Image by number; running it frees the Image's space."""
        if len(arguments) != 4:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        number = int.from_bytes(arguments)
        if all(image.number != number for image in self._state.payload_store):
            raise CommandRefused(FailureReason.NO_SUCH_IMAGE)
        if self.in_file_downlink(number):
            raise CommandRefused(FailureReason.IN_FILE_DOWNLINK)

        def delete(_: datetime) -> None:
            kept = tuple(image for image in self._state.payload_store if image.number != number)
            self._state = replace(self._state, payload_store=kept)

        return delete

    def _accept_downlink(self, arguments: bytes) -> Callable[[datetime], None]:
        """Check FS_DOWNLINK of one Image by number; it waits behind any asked for before it."""
        if len(arguments) != 4:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        number = int.from_bytes(arguments)
        if all(image.number != number for image in self._state.payload_store):
            raise CommandRefused(FailureReason.NO_SUCH_IMAGE)
        if len(self._state.downlink_queue) >= DOWNLINK_QUEUE_SIZE:
            raise CommandRefused(FailureReason.DOWNLINK_QUEUE_FULL)

        def queue(_: datetime) -> None:
            state = self._state
            self._state = replace(state, downlink_queue=(*state.downlink_queue, number))

        return queue

    def _accept_capture(self, arguments: bytes) -> Callable[[datetime], None]:
        """Check IMG_CAPTURE; its Image waits for a tick that finds the spacecraft ready.

        Safe mode keeps the imager off. One Image at a time, waiting or being taken, and only one
        that fits.
        """
        if len(arguments) != 1 or arguments[0] not in iter(Bands):
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        bands = Bands(arguments[0])
        assert self._imager is not None
        self._refuse_in_safe_mode()
        if self.imager_busy:
            raise CommandRefused(FailureReason.IMAGER_BUSY)
        if self.payload_used_bytes + self._imager.image_bytes(bands) > self._imager.store_bytes:
            raise CommandRefused(FailureReason.PAYLOAD_STORE_FULL)

        def wait(utc: datetime) -> None:
            self._state = replace(
                self._state,
                waiting_image=WaitingImage(bands, time_tagged=self._holding, since=utc),
            )

        return wait

    def _accept_adcs_mode(self, arguments: bytes) -> Callable[[datetime], None]:
        """Check ADCS_MODE: NADIR waits for NOMINAL, as safe mode keeps the arrays on the Sun."""
        # TARGET needs its point, so only ADCS_TARGET sets it.
        if (
            len(arguments) != 1
            or arguments[0] not in iter(AdcsMode)
            or arguments[0] == AdcsMode.TARGET
        ):
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        mode = AdcsMode(arguments[0])
        if mode is AdcsMode.NADIR:
            self._refuse_in_safe_mode()
        return self._set(adcs_mode=mode)

    def _accept_adcs_target(self, arguments: bytes) -> Callable[[datetime], None]:
        """Check ADCS_TARGET: a point on the Earth, waiting for NOMINAL as NADIR does."""
        if len(arguments) != _TARGET_ARGUMENTS.size:
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        latitude, longitude = (
            value * MICRODEGREES for value in _TARGET_ARGUMENTS.unpack(arguments)
        )
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        self._refuse_in_safe_mode()
        target = GroundTarget(latitude, longitude)

        def run(_: datetime) -> None:
            self._state = replace(self._state, adcs_mode=AdcsMode.TARGET, target=target)

        return run

    def _accept_heater(self, arguments: bytes) -> Callable[[datetime], None]:
        """Check HEATER: OFF waits for NOMINAL, as safe mode keeps the battery warm."""
        if len(arguments) != 1 or arguments[0] not in iter(HeaterMode):
            raise CommandRefused(FailureReason.ARGUMENT_OUT_OF_RANGE)
        mode = HeaterMode(arguments[0])
        if mode is HeaterMode.OFF:
            self._refuse_in_safe_mode()
        return self._set(heater_mode=mode)

    def take_reports(self, room: int) -> list[Report]:
        """Remove and return the oldest waiting reports that fit together in `room` octets."""
        taken: list[Report] = []
        while self._outbox and self._outbox[0].length <= room:
            report = self._outbox.popleft()
            room -= report.length
            taken.append(report)
        return taken

    def _report(self, subtype: int, source_data: bytes, utc: datetime) -> Report:
        report = Report(VERIFICATION_SERVICE, subtype, source_data, self.onboard_time(utc))
        self._send(report)
        return report

    def _send(self, report: Report) -> None:
        if self._holding:
            self._hold(report)
            return
        if len(self._outbox) == OUTBOX_SIZE:
            dropped = self._outbox.popleft()
            logger.warning(
                "The report outbox is full; dropped TM[%d,%d] from %s",
                dropped.service,
                dropped.subtype,
                dropped.onboard_time.isoformat(),
            )
        self._outbox.append(report)

    def _hold(self, report: Report) -> None:
        held = self._state.held_reports
        if len(held) == HELD_REPORTS_SIZE:
            logger.warning(
                "The held reports are full; dropped TM[%d,%d] from %s",
                held[0].service,
                held[0].subtype,
                held[0].onboard_time.isoformat(),
            )
            held = held[1:]
        self._state = replace(self._state, held_reports=(*held, report))


def _is_capture(entry: ScheduleEntry) -> bool:
    """Whether `entry` runs IMG_CAPTURE."""
    command = decode_tc_packet(entry.packet)
    return (command.service, command.subtype) == (
        FUNCTION_MANAGEMENT_SERVICE,
        PERFORM_FUNCTION,
    ) and int.from_bytes(command.application_data[:2]) == IMG_CAPTURE_FUNCTION
