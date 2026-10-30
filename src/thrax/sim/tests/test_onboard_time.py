"""Onboard time's conversions, against Skyfield's leap seconds and the worked example in
`docs/notes/onboard-time.md`."""

from datetime import UTC, datetime, timedelta

import pytest
from skyfield.api import load

from thrax.sim.ccsds import cuc_time, from_cuc_time, gps_seconds
from thrax.sim.onboard.schedule import decode_release_time, release_time_octets

CUC_RESOLUTION_S = 1 / 65536

# The worked example: a Housekeeping packet BALKAN-2-SIM sent on 2026-10-30, from Yamcs's archive.
PACKET_TIME_OCTETS = bytes.fromhex("580efe9f0000")
PACKET_ONBOARD_TIME = datetime(2026, 10, 30, 6, 41, 17, tzinfo=UTC)
OFFSET = timedelta(seconds=3.25)
"""3 days and 6 hours since the clock was set, at 1 s a day."""
TX_ON_AT = datetime(2026, 10, 30, 18, 0, tzinfo=UTC)
TX_ON_RELEASE_OCTETS = bytes.fromhex("6ae4db234000")


@pytest.mark.parametrize(
    "utc",
    [
        datetime(2017, 1, 1, tzinfo=UTC),
        datetime(2026, 5, 3, 12, 30, 45, tzinfo=UTC),
        datetime(2026, 10, 30, 6, 41, 17, tzinfo=UTC),
        datetime(2030, 2, 28, 23, 59, 59, tzinfo=UTC),
    ],
)
def test_gps_seconds_count_the_leap_seconds_skyfield_knows(utc):
    timescale = load.timescale()
    # GPS time runs a constant 19 s behind TAI, so its epoch is 1980-01-06 00:00:19 TAI.
    gps_epoch_tai = timescale.tai(1980, 1, 6, 0, 0, 19).tai
    elapsed_s = (timescale.from_datetime(utc).tai - gps_epoch_tai) * 86_400

    assert gps_seconds(utc) == round(elapsed_s)


@pytest.mark.parametrize("microseconds", [0, 1, 15, 15_259, 500_000, 999_999])
def test_a_time_goes_through_cuc_and_back_to_its_resolution(microseconds):
    utc = PACKET_ONBOARD_TIME + timedelta(microseconds=microseconds)

    back = from_cuc_time(cuc_time(utc))

    assert abs((utc - back).total_seconds()) <= CUC_RESOLUTION_S / 2


@pytest.mark.parametrize("octets", ["580efe9f0000", "580efe9f8000", "580efe9fffff", "580efea00001"])
def test_cuc_octets_go_to_a_time_and_back_unchanged(octets):
    assert cuc_time(from_cuc_time(bytes.fromhex(octets))).hex() == octets


def test_the_worked_packet_time_turns_into_utc_and_back():
    onboard = from_cuc_time(PACKET_TIME_OCTETS)
    utc = onboard - OFFSET

    assert onboard == PACKET_ONBOARD_TIME
    assert utc == datetime(2026, 10, 30, 6, 41, 13, 750_000, tzinfo=UTC)
    assert cuc_time(utc + OFFSET) == PACKET_TIME_OCTETS


def test_the_worked_release_time_is_the_utc_plus_the_offset_from_the_unix_epoch():
    octets = release_time_octets(TX_ON_AT + OFFSET)

    assert octets == TX_ON_RELEASE_OCTETS
    assert decode_release_time(octets) - OFFSET == TX_ON_AT
