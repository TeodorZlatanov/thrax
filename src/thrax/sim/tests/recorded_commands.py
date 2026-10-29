"""TC Frames exactly as Yamcs 5.13.7 sent them, for tests that need a real Command's bytes.

Caught on 2026-10-29 from the thrax-test instance's TC link, like the recorded PING.
"""

SET_MODE_SAFE = bytes.fromhex("20b20016001864c00000092f08010000000102240a1e1b")
SET_MODE_NOMINAL = bytes.fromhex("20b20016001864c00100092f08010000000101cc201e1b")
TX_ON = bytes.fromhex("20b20015001864c00000082f0801000000023b3d4d87")
TX_OFF = bytes.fromhex("20b20015001864c00100082f08010000000344594d87")
HK_ON = bytes.fromhex("20b20014001864c00200072f0305000001ec59c915")
HK_OFF = bytes.fromhex("20b20014001864c00300072f03060000019ca6c915")
HK_INTERVAL_10_S = bytes.fromhex("20b20016001864c00400092f031f000001000a214c1e1b")
