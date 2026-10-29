"""The Onboard Schedule's packets: time-tagged Commands as PUS 11 carries them (ECSS-E-ST-70-41C).

An insert (TC[11,4]) holds N = 1, then the release time, then the whole TC packet to run, its CRC
included. Yamcs builds it with no sub-schedule or group fields. The release time is a CUC time, 4
octets of seconds and 2 of 1/65536 s, counted from the Unix epoch, because Yamcs has no time
correlation to turn UTC into onboard time.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

SCHEDULING_SERVICE = 11
ENABLE_SCHEDULE = 1
DISABLE_SCHEDULE = 2
INSERT = 4
DELETE_BY_REQUEST_ID = 5
SUMMARY_REPORT = 13
SUMMARY_REPORT_ALL = 17

CAPACITY = 16
"""Entries the Onboard Schedule holds (Thrax assumption): the list report fits one packet."""

UNIX_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_RELEASE_TIME_LENGTH = 6
_FRACTIONS_PER_SECOND = 1 << 16


class MalformedInsert(ValueError):
    """An insert whose layout BALKAN-2-SIM can't read."""


@dataclass(frozen=True)
class ScheduleEntry:
    """One time-tagged Command waiting onboard."""

    release_utc: datetime
    packet: bytes
    """The TC packet to run, as it arrived inside the insert."""

    @property
    def request_id(self) -> bytes:
        """The packet's first four octets, which its reports repeat when it runs."""
        return self.packet[:4]

    @property
    def apid(self) -> int:
        """The APID of the Command to run."""
        return int.from_bytes(self.packet[:2]) & 0x7FF

    @property
    def sequence_count(self) -> int:
        """The sequence count of the Command to run; with its APID, it names the entry."""
        return int.from_bytes(self.packet[2:4]) & 0x3FFF


def release_time(data: bytes) -> datetime:
    """Return the UTC a 6-octet CUC release time names."""
    seconds = int.from_bytes(data[:4])
    fraction = int.from_bytes(data[4:_RELEASE_TIME_LENGTH])
    return UNIX_EPOCH + timedelta(seconds=seconds + fraction / _FRACTIONS_PER_SECOND)


def decode_insert(application_data: bytes) -> ScheduleEntry:
    """Return the one entry a TC[11,4]'s application data carries; raises MalformedInsert."""
    if len(application_data) < 1 + _RELEASE_TIME_LENGTH:
        raise MalformedInsert(f"{len(application_data)} octets is shorter than N and a time")
    if application_data[0] != 1:
        raise MalformedInsert(f"N = {application_data[0]}; BALKAN-2-SIM takes one at a time")
    return ScheduleEntry(
        release_utc=release_time(application_data[1 : 1 + _RELEASE_TIME_LENGTH]),
        packet=application_data[1 + _RELEASE_TIME_LENGTH :],
    )
