"""Onboard store TC Frames exactly as Yamcs 5.13.7 sent them.

Caught on 2026-10-30 from the thrax-test instance's TC link.
"""

from datetime import UTC, datetime

DUMP = bytes.fromhex("20b2001c001864c001000f2f0f09000001580ecac2580f262af3a3b4bd")
"""DUMP (TC[15,9]) of 2026-10-30 03:00:00 to 09:30:00, sequence count 1."""
DUMP_FROM = datetime(2026, 10, 30, 3, 0, tzinfo=UTC)
DUMP_TO = datetime(2026, 10, 30, 9, 30, tzinfo=UTC)

DUMP_REVERSED = bytes.fromhex("20b2001c001864c002000f2f0f09000001580f262a580ecac2ddd7b4bd")
"""DUMP of 2026-10-30 09:30:00 to 03:00:00, a span that ends before it starts; count 2."""

CLEAR_STORE = bytes.fromhex("20b20018001864c000000b2f0f0b000001ffffffffc0468335")
"""CLEAR_STORE (TC[15,11]) up to the largest time, so everything; sequence count 0."""

SPAN_START = 5 + 6 + 5 + 1
"""Where the span starts in the Frame: after the Frame header, the packet's headers and store ID."""
