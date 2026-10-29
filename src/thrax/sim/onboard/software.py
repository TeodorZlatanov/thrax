"""The Onboard Software: it runs each Command that reaches BALKAN-2-SIM, and says what goes down."""

import logging
from collections import deque
from dataclasses import dataclass, replace
from datetime import datetime
from enum import IntEnum
from typing import Protocol

from thrax.sim.ccsds import pus_tm_packet
from thrax.sim.housekeeping import Housekeeping, OnboardMode, TransmitterState, housekeeping_packet
from thrax.sim.onboard.telecommand import COMMAND_APID, DroppedFrame, decode_tc_frame

OUTBOX_SIZE = 64
"""Reports waiting to go down: far more than one Pass's Commands make."""

VERIFICATION_SERVICE = 1
ACCEPTANCE_SUCCESS = 1
ACCEPTANCE_FAILURE = 2
COMPLETION_SUCCESS = 7
TEST_SERVICE = 17
PING = 1
PING_REPLY = 2

_TM_HEADERS_LENGTH = 6 + 13 + 2
"""The primary and PUS-C secondary headers and the CRC around a TM packet's source data."""

logger = logging.getLogger(__name__)


class Readings(Protocol):
    """What the power sensors read, as the Onboard Software sees them: it can't reach further."""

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
        """The power the panels deliver."""
        ...

    @property
    def solar_array_current_a(self) -> float:
        """The panels' current."""
        ...

    @property
    def bus_load_w(self) -> float:
        """The whole bus load."""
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


class FailureReason(IntEnum):
    """Why a Command failed, as its failure report carries it (Thrax assumption, as in XTCE)."""

    UNKNOWN_COMMAND = 1


@dataclass(frozen=True)
class Report:
    """A TM packet waiting to go down, still without its sequence count."""

    service: int
    subtype: int
    source_data: bytes
    utc: datetime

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
            utc=self.utc,
            source_data=self.source_data,
        )


@dataclass(frozen=True)
class HousekeepingDue:
    """A Housekeeping sample waiting to go down; its packet counter is its own sequence count."""

    sample: Housekeeping
    utc: datetime

    @property
    def length(self) -> int:
        """The octets the packet will take in a Frame."""
        return len(self.packet(0))

    def packet(self, sequence_count: int) -> bytes:
        """Return the Housekeeping packet with `sequence_count`, which it also reports as sent."""
        return housekeeping_packet(
            replace(self.sample, packets_sent=sequence_count),
            sequence_count=sequence_count,
            utc=self.utc,
        )


class OnboardSoftware:
    """Runs each Command that arrives, samples Housekeeping, and holds what waits to go down.

    Every Command gets a PUS 1 acceptance report and, once it has run, a completion report, whatever
    its acknowledgement flags say. A Frame that can't be trusted is dropped with no report at all.
    The physics follows the two switches it sets, `platform_draw_safe` and `transmitter_on`.
    """

    def __init__(self, *, live_mission_start: datetime, transmit_power_dbm: float) -> None:
        """Start with nothing waiting; Housekeeping's uptime counts from `live_mission_start`."""
        self._live_mission_start = live_mission_start
        self._transmit_power_dbm = transmit_power_dbm
        self._outbox: deque[Report] = deque()
        self._housekeeping: HousekeepingDue | None = None

    @property
    def platform_draw_safe(self) -> bool:
        """Whether the platform runs at its safe mode draw."""
        return False

    @property
    def transmitter_on(self) -> bool:
        """Whether the transmitter is on; with it off, nothing goes down."""
        return True

    def tick(self, utc: datetime, readings: Readings) -> None:
        """Take the sensors' readings at `utc`, once a second, and sample Housekeeping."""
        self._housekeeping = HousekeepingDue(
            Housekeeping(
                state_of_charge_pct=readings.state_of_charge_pct,
                battery_voltage_v=readings.battery_voltage_v,
                battery_current_a=readings.battery_current_a,
                solar_input_w=readings.solar_input_w,
                solar_array_current_a=readings.solar_array_current_a,
                bus_load_w=readings.bus_load_w,
                mode=OnboardMode.NOMINAL,
                uptime_s=int((utc - self._live_mission_start).total_seconds()),
                transmitter=TransmitterState.ON,
                transmit_power_dbm=self._transmit_power_dbm,
                packets_sent=0,
            ),
            utc,
        )

    def take_packets(self, room: int) -> list[Outgoing]:
        """Remove and return what goes down next in `room` octets: Housekeeping, then reports."""
        taken: list[Outgoing] = []
        if self._housekeeping is not None and self._housekeeping.length <= room:
            taken.append(self._housekeeping)
            room -= self._housekeeping.length
            self._housekeeping = None
        return taken + self.take_reports(room)

    def receive(self, frame: bytes, utc: datetime) -> None:
        """Take one TC Frame that reached the spacecraft at `utc`, and run its Command."""
        try:
            command = decode_tc_frame(frame)
        except DroppedFrame as reason:
            logger.info("Dropped an uplink Frame: %s", reason)
            return
        if (command.service, command.subtype) == (TEST_SERVICE, PING):
            self._report(ACCEPTANCE_SUCCESS, command.request_id, utc)
            self._send(Report(TEST_SERVICE, PING_REPLY, b"", utc))
            self._report(COMPLETION_SUCCESS, command.request_id, utc)
        else:
            self._report(
                ACCEPTANCE_FAILURE,
                command.request_id + bytes([FailureReason.UNKNOWN_COMMAND]),
                utc,
            )

    def take_reports(self, room: int) -> list[Report]:
        """Remove and return the oldest waiting reports that fit together in `room` octets."""
        taken: list[Report] = []
        while self._outbox and self._outbox[0].length <= room:
            report = self._outbox.popleft()
            room -= report.length
            taken.append(report)
        return taken

    def _report(self, subtype: int, source_data: bytes, utc: datetime) -> None:
        self._send(Report(VERIFICATION_SERVICE, subtype, source_data, utc))

    def _send(self, report: Report) -> None:
        if len(self._outbox) == OUTBOX_SIZE:
            dropped = self._outbox.popleft()
            logger.warning(
                "The report outbox is full; dropped TM[%d,%d] from %s",
                dropped.service,
                dropped.subtype,
                dropped.utc.isoformat(),
            )
        self._outbox.append(report)
