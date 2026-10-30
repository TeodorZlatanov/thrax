"""HEATER's TC Frames exactly as Yamcs 5.13.7 sent them.

Caught on 2026-10-30 from the thrax-test instance's TC link, like the recorded PING.
"""

from datetime import UTC, datetime

HEATER_AUTO = bytes.fromhex("20b20016001864c00000092f08010000000501d8ad1e1b")
HEATER_OFF = bytes.fromhex("20b20016001864c00100092f0801000000050230871e1b")

TIME_TAGGED_HEATER_OFF = bytes.fromhex(
    "20b2002a001864c003001d2d0b040000016ae4db2000001864c00200092f08010000000502487d6239a7b0"
)
"""HEATER OFF inside a TC[11,4] insert, to run at `TIME_TAGGED_HEATER_OFF_AT`."""
TIME_TAGGED_HEATER_OFF_AT = datetime(2026, 10, 30, 18, 0, tzinfo=UTC)
