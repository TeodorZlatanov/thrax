"""The Onboard store's Commands as PUS 15 carries them (ECSS-E-ST-70-41C), with one store.

A by-time-range retrieval (TC[15,9]) holds the packet store ID, then the span's start and end, each
4 octets of whole seconds of onboard time from the GPS epoch, the same count as a packet's time.
"""

import struct
from datetime import datetime

from thrax.sim.ccsds import from_gps_seconds

STORAGE_SERVICE = 15
BY_TIME_RANGE_RETRIEVAL = 9

STORE_ID = 1
"""The one packet store, in one octet (Thrax assumption)."""

STORE_CAPACITY = 10_080
"""Seven days of Housekeeping at one packet every `RECORD_EVERY_S` (Thrax choice, in tech.md)."""

RECORD_EVERY_S = 60

DUMPED_PER_SECOND = 3
"""Dumped packets per second beside live Housekeeping: about 24 hours of recording in 8 minutes."""

_SPAN = struct.Struct(">BII")


class MalformedSpan(ValueError):
    """A retrieval whose layout or store ID BALKAN-2-SIM can't read."""


def decode_span(application_data: bytes) -> tuple[datetime, datetime]:
    """Return a retrieval's start and end; raises MalformedSpan."""
    if len(application_data) != _SPAN.size:
        raise MalformedSpan(f"{len(application_data)} octets, not {_SPAN.size}")
    store_id, start, end = _SPAN.unpack(application_data)
    if store_id != STORE_ID:
        raise MalformedSpan(f"no packet store {store_id}")
    return from_gps_seconds(start), from_gps_seconds(end)
