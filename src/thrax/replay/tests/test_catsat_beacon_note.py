"""`docs/notes/catsat-beacon.md`'s answers, worked from one real CatSat beacon and real eclipses.

The hand steps below read the octets the way the note does, and are held to satnogs-decoders and
to CatSat's spacecraft database, so the hand, the reference and the database agree.
"""

import struct
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from satnogsdecoders import decoder
from satnogsdecoders.decoder.catsat import Catsat

from thrax.astro.eclipse import find_eclipses
from thrax.astro.propagation import Orbit
from thrax.replay.tests.recorded_catsat import (
    CATSAT_ELEMENT_SET,
    CATSAT_ELEMENT_SET_2_NOV,
    CATSAT_FRAMES,
    ECLIPSE_BEACONS,
)

BEACON = CATSAT_FRAMES[1].frame
"""The note's beacon: type 1, heard by KB9JHU on 1 November 2026 at 07:09:30 UTC."""

PAPER_TOLERANCE = {"volts": 0.0005, "celsius": 0.05}
"""How close the hand-calculated answers must come: the last digit each value carries."""
PAPER_ANSWERS: list[dict[str, float]] = []
"""The hand-calculated answers to parts 4 and 5: the P60 battery voltage and the OBC temperature."""


def csp_header(frame: bytes) -> dict[str, int]:
    """Part 1: the CSP header's 32 bits, most significant octet first, cut 2-5-5-6-6-4-4."""
    word = int.from_bytes(frame[0:4], "big")
    return {
        "priority": word >> 30,
        "source": (word >> 25) & 0b11111,
        "destination": (word >> 20) & 0b11111,
        "destination_port": (word >> 14) & 0b111111,
        "source_port": (word >> 8) & 0b111111,
        "reserved": (word >> 4) & 0b1111,
        "flags": word & 0b1111,
    }


def beacon_header(frame: bytes) -> dict[str, int]:
    """Part 2: protocol version, beacon type and version, one octet each, then the satellite id."""
    return {
        "protocol_version": frame[4],
        "type": frame[5],
        "version": frame[6],
        "satellite_id": int.from_bytes(frame[7:9], "big"),
    }


@dataclass(frozen=True)
class ElementHeader:
    """An element's header: its checksum, the onboard time in Unix seconds, and its source."""

    checksum: int
    unix_seconds: int
    onboard_time: datetime
    source: int


def element_header(frame: bytes) -> ElementHeader:
    """Part 3: the first element's header, octets 9 to 16."""
    seconds = int.from_bytes(frame[11:15], "big")
    return ElementHeader(
        checksum=int.from_bytes(frame[9:11], "big"),
        unix_seconds=seconds,
        onboard_time=datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=seconds),
        source=int.from_bytes(frame[15:17], "big"),
    )


def p60_battery_volts(frame: bytes) -> float:
    """Part 4: octets 70 and 71, unsigned millivolts."""
    return int.from_bytes(frame[70:72], "big") / 1000


def computer_celsius(frame: bytes) -> float:
    """Part 5: octets 17 and 18, signed tenths of a degree."""
    return struct.unpack(">h", frame[17:19])[0] / 10


REFERENCE = decoder.get_fields(Catsat.from_bytes(BEACON))


def test_part_1_the_csp_header():
    assert BEACON[0:4].hex(" ") == "83 e7 80 01"
    assert csp_header(BEACON) == {
        "priority": 2,
        "source": 1,
        "destination": 30,
        "destination_port": 30,
        "source_port": 0,
        "reserved": 0,
        "flags": 0b0001,
    }


def test_satnogs_decoders_reads_the_csp_header_octets_the_other_way_round():
    # Its CatSat definition takes the last octet as the most significant. That reading sets the
    # reserved bits, which CSP keeps at zero, so the note follows CSP's own order.
    word = int.from_bytes(BEACON[0:4], "little")
    assert (word >> 4) & 0b1111 != 0


def test_part_2_the_beacon_header():
    assert beacon_header(BEACON) == {
        "protocol_version": 1,
        "type": 1,
        "version": 2,
        "satellite_id": 0x029A,
    }
    assert beacon_header(BEACON)["type"] == REFERENCE["type"]


def test_part_3_the_element_header():
    header = element_header(BEACON)

    assert header.checksum == 0x76EE
    assert header.unix_seconds == 1_793_516_970 == REFERENCE["bcn1_timestamp"]
    # 20,758 whole days after 1 January 1970 is 1 November 2026; 25,770 s more is 07:09:30.
    assert divmod(1_793_516_970, 86_400) == (20_758, 25_770)
    assert header.onboard_time == datetime(2026, 11, 1, 7, 9, 30, tzinfo=UTC)
    assert header.source == 1


def test_parts_4_and_5_the_values_match_satnogs_decoders_and_the_database():
    # catsat.xml puts P60_BATT_V at bit 560 and OBC_TEMP_MCU at bit 136: octets 70 and 17.
    assert (560 // 8, 136 // 8) == (70, 17)
    assert p60_battery_volts(BEACON) == pytest.approx(16.288)
    assert p60_battery_volts(BEACON) == pytest.approx(REFERENCE["p60_batt_v"] / 1000)
    assert computer_celsius(BEACON) == pytest.approx(38.3)
    assert computer_celsius(BEACON) == pytest.approx(REFERENCE["obc_temp_mcu"] / 10)


@pytest.mark.parametrize("answer", PAPER_ANSWERS)
def test_the_hand_calculations(answer):
    assert answer["volts"] == pytest.approx(p60_battery_volts(BEACON), abs=PAPER_TOLERANCE["volts"])
    assert answer["celsius"] == pytest.approx(
        computer_celsius(BEACON), abs=PAPER_TOLERANCE["celsius"]
    )


def solar_input_ma(frame: bytes) -> int:
    """The six solar input currents of a type 5 beacon, summed, in mA."""
    fields = decoder.get_fields(Catsat.from_bytes(frame))
    return sum(fields[f"acu_cin_{index}"] for index in range(6))


def onboard(frame: bytes) -> datetime:
    """A beacon's onboard time, from its first element header."""
    return element_header(frame).onboard_time


def eclipse_edge(orbit: Orbit, around: datetime) -> tuple[datetime, bool]:
    """The predicted eclipse edge nearest `around`, and whether `around` is in the shadow."""
    eclipses = find_eclipses(
        orbit, start=around - timedelta(hours=1), end=around + timedelta(hours=1)
    )
    inside = any(each.entry <= around < each.exit for each in eclipses)
    edges = [each.entry for each in eclipses] + [each.exit for each in eclipses]
    return min(edges, key=lambda edge: abs(edge - around)), inside


def test_the_solar_inputs_fall_where_the_orbit_puts_catsat_in_the_shadow():
    orbit = Orbit(CATSAT_ELEMENT_SET)
    sunlit, dark = ECLIPSE_BEACONS

    sunlit_edge, sunlit_inside = eclipse_edge(orbit, onboard(sunlit.frame))
    dark_edge, dark_inside = eclipse_edge(orbit, onboard(dark.frame))

    # 11 and 12 days before the element set's epoch, a beacon 50 s before the predicted entry
    # still reads full sunlight, and one 337 s before the predicted exit reads only the sensors'
    # offsets.
    assert not sunlit_inside and solar_input_ma(sunlit.frame) > 3000
    assert (sunlit_edge - onboard(sunlit.frame)).total_seconds() == pytest.approx(50, abs=1)
    assert dark_inside and solar_input_ma(dark.frame) < 100
    assert (dark_edge - onboard(dark.frame)).total_seconds() == pytest.approx(337, abs=1)


@pytest.mark.parametrize(
    ("day", "apart_s"),
    [
        (datetime(2026, 10, 19, 21, tzinfo=UTC), 718),
        (datetime(2026, 10, 25, 4, tzinfo=UTC), 269),
        (datetime(2026, 10, 30, 5, tzinfo=UTC), 30),
        (datetime(2026, 11, 1, 7, tzinfo=UTC), 1),
    ],
)
def test_two_element_sets_a_day_apart_drift_apart_going_back(day, apart_s):
    # CatSat is decaying: each element set carries its own drag, and going back two weeks the
    # two disagree on an eclipse entry by minutes.
    def entry(element_set: dict) -> datetime:
        eclipses = find_eclipses(Orbit(element_set), start=day, end=day + timedelta(hours=2))
        return next(each.entry for each in eclipses if not each.cut_at_start)

    apart = (entry(CATSAT_ELEMENT_SET_2_NOV) - entry(CATSAT_ELEMENT_SET)).total_seconds()

    assert apart == pytest.approx(apart_s, abs=3)
