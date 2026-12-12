"""The hand-built Command packet, held to the one Yamcs encodes."""

from thrax.sim.onboard.telecommand import decode_tc_frame
from thrax.sim.tests.command_by_hand import ping_frame_by_hand
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME, RECORDED_PING_SEQUENCE_COUNT


def test_the_hand_build_rebuilds_the_recorded_ping_exactly():
    assert ping_frame_by_hand(RECORDED_PING_SEQUENCE_COUNT) == RECORDED_PING_FRAME


def test_the_worked_example_decodes_to_ping_with_sequence_count_1():
    command = decode_tc_frame(bytes.fromhex("20b20013001864c00100062f11010000d8a9c618"))

    assert (command.service, command.subtype, command.sequence_count) == (17, 1, 1)
