"""The Onboard Software: it takes each Command that reaches BALKAN-2-SIM and reports on it."""

import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum

from thrax.sim.ccsds import pus_tm_packet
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


class OnboardSoftware:
    """Runs each Command that arrives and keeps its reports until the downlink takes them.

    Every Command gets a PUS 1 acceptance report and, once it has run, a completion report, whatever
    its acknowledgement flags say. A Frame that can't be trusted is dropped with no report at all.
    """

    def __init__(self) -> None:
        """Start with no reports waiting."""
        self._outbox: deque[Report] = deque()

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
