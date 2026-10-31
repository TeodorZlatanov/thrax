"""The payload Commands' TC Frames exactly as Yamcs 5.13.7 sent them.

Caught on 2026-10-31 from the thrax-test instance's TC link, like the recorded PING.
"""

from datetime import UTC, datetime

IMG_CAPTURE_PAN = bytes.fromhex("20b20016001864c00000092f080100000006018dfe1e1b")
IMG_CAPTURE_ALL = bytes.fromhex("20b20016001864c00100092f0801000000060265d41e1b")

TIME_TAGGED_IMG_CAPTURE_PAN = bytes.fromhex(
    "20b2002a001864c003001d2d0b040000016ae62ca000001864c00200092f080100000006012d4da947a7b0"
)
"""IMG_CAPTURE PAN inside a TC[11,4] insert, to run at `TIME_TAGGED_IMG_CAPTURE_PAN_AT`."""
TIME_TAGGED_IMG_CAPTURE_PAN_AT = datetime(2026, 10, 31, 18, 0, tzinfo=UTC)
