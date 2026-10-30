"""The onboard clock's TC Frame exactly as Yamcs 5.13.7 sent it.

Caught on 2026-10-30 from the thrax-test instance's TC link.
"""

SET_ONBOARD_TIME = bytes.fromhex("20b20013001864c00000062f098000000d74c618")
"""SET_ONBOARD_TIME (TC[9,128], a Thrax-defined subtype), sequence count 0."""
