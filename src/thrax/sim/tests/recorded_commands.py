"""TC Frames exactly as Yamcs 5.13.7 sent them, for tests that need a real Command's bytes.

Caught on 2026-10-29 from the thrax-test instance's TC link, like the recorded PING.
"""

SET_MODE_SAFE = bytes.fromhex("20b20016001864c00000092f08010000000102240a1e1b")
SET_MODE_NOMINAL = bytes.fromhex("20b20016001864c00100092f08010000000101cc201e1b")
