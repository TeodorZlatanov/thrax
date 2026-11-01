"""SBAND_TX's TC Frames exactly as Yamcs 5.13.7 sent them.

Caught on 2026-11-01 from the thrax-test instance's TC link, like the recorded PING.
"""

from datetime import UTC, datetime

SBAND_TX_ON = bytes.fromhex("20b20016001864c00000092f080100000009019dc01e1b")
SBAND_TX_OFF = bytes.fromhex("20b20016001864c00100092f0801000000090275ea1e1b")

TIME_TAGGED_SBAND_TX_ON = bytes.fromhex(
    "20b2002a001864c003001d2d0b040000016ae77e2000001864c00200092f080100000009013d735320a7b0"
)
"""SBAND_TX ON inside a TC[11,4] insert, to run at `TIME_TAGGED_SBAND_TX_ON_AT`."""
TIME_TAGGED_SBAND_TX_ON_AT = datetime(2026, 11, 1, 18, 0, tzinfo=UTC)

FS_DOWNLINK_1 = bytes.fromhex("20b20019001864c000000c2f08010000000a00000001aada411d")
FS_DOWNLINK_42 = bytes.fromhex("20b20019001864c001000c2f08010000000a0000002a44b2411d")
