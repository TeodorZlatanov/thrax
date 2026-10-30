"""Time-tagged TC Frames exactly as Yamcs 5.13.7 sent them, wrapped in a TC[11,4] insert.

Caught on 2026-10-29 from the thrax-test instance's TC link, each issued with the pus11ScheduleAt
option. In each, the wrapper's sequence count is one more than the Command's inside it.
"""

from datetime import UTC, datetime

TIME_TAGGED_PING = bytes.fromhex(
    "20b20027001864c00d001a2d0b040000016ae389a000001864c00c00062f110100008ecd722e7210"
)
"""PING, to run at 2026-10-29 18:00:00 UTC; the wrapper is sequence count 13, PING 12."""
TIME_TAGGED_PING_AT = datetime(2026, 10, 29, 18, 0, tzinfo=UTC)

TIME_TAGGED_TX_OFF = bytes.fromhex(
    "20b20029001864c00f001c2d0b040000016ae38bf880001864c00e00082f08010000000312e8c6c9b74d"
)
"""TX OFF, to run at 2026-10-29 18:10:00.5 UTC; the wrapper is sequence count 15, TX OFF 14."""
TIME_TAGGED_TX_OFF_AT = datetime(2026, 10, 29, 18, 10, 0, 500_000, tzinfo=UTC)

TIME_TAGGED_HK_INTERVAL_10_S = bytes.fromhex(
    "20b2002a001864c011001d2d0b040000016ae38e5000001864c01000092f031f000001000a2536a080a7b0"
)
"""HK_INTERVAL 10 s, to run at 2026-10-29 18:20:00 UTC; the wrapper is 17, the Command 16."""
TIME_TAGGED_HK_INTERVAL_AT = datetime(2026, 10, 29, 18, 20, tzinfo=UTC)

WRAPPER_START = 5
"""Where the TC[11,4] packet starts in the Frame, after the Frame header."""
INNER_START = WRAPPER_START + 6 + 5 + 1 + 6
"""Where the Command inside starts: after the wrapper's headers, N and the release time."""

SCHEDULE_LIST = bytes.fromhex("20b20013001864c00000062f0b110000af15c618")
"""SCHEDULE_LIST (TC[11,17]), sequence count 0."""

SCHEDULE_DELETE_PING = bytes.fromhex("20b2001a001864c000000d2f0b0500000100000064000cd579f38d")
"""SCHEDULE_DELETE (TC[11,5]) of APID 100, sequence count 12: the time-tagged PING's entry."""

SCHEDULE_ENABLE = bytes.fromhex("20b20013001864c00000062f0b010000ec76c618")
"""SCHEDULE_ENABLE (TC[11,1]), sequence count 0."""
SCHEDULE_DISABLE = bytes.fromhex("20b20013001864c00100062f0b020000f2f5c618")
"""SCHEDULE_DISABLE (TC[11,2]), sequence count 1."""
