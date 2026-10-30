"""ADCS_MODE's TC Frames exactly as Yamcs 5.13.7 sent them.

Caught on 2026-10-30 from the thrax-test instance's TC link, like the recorded PING.
"""

from datetime import UTC, datetime

ADCS_MODE_DETUMBLE = bytes.fromhex("20b20016001864c00000092f08010000000401eb9c1e1b")
ADCS_MODE_SUN = bytes.fromhex("20b20016001864c00100092f0801000000040203b61e1b")
ADCS_MODE_NADIR = bytes.fromhex("20b20016001864c00200092f080100000004036b6d1e1b")

TIME_TAGGED_NADIR = bytes.fromhex(
    "20b2002a001864c004001d2d0b040000016ae4db2000001864c00300092f08010000000403b324f885a7b0"
)
"""ADCS_MODE NADIR inside a TC[11,4] insert, to run at `TIME_TAGGED_NADIR_AT`."""
TIME_TAGGED_NADIR_AT = datetime(2026, 10, 30, 18, 0, tzinfo=UTC)
