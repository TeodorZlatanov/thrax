"""Real CatSat Frames as SatNOGS kept them, recorded on 2026-11-01 and 2 for the Replay tests.

SatNOGS's data are CC BY-SA 4.0. Each is one beacon, keyed by its beacon type, with the SatNOGS
observation that heard it and the second SatNOGS received it, from the name of its data file.
"""

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class RecordedFrame:
    """One CatSat Frame as SatNOGS kept it, and when and in which observation it was heard."""

    frame: bytes
    received_at: datetime
    observation: int


CATSAT_FRAMES: dict[int, RecordedFrame] = {
    1: RecordedFrame(
        frame=bytes.fromhex(
            "83e78001010102029a76ee6ae6e5aa0001017f13016ae6e5aaaa6b6ae6e5aa00013fc10015000043"
            "90f2076ae6e5aa00050197000100000000fbc36ae6e5aa000800008f92033fa0ffac4f056ae6e5aa"
            "00090056000a0007000600050006001100520006be66a63b4be3f9b8"
        ),
        received_at=datetime(2026, 11, 1, 7, 9, 30, tzinfo=UTC),
        observation=15335097,
    ),
    2: RecordedFrame(
        frame=bytes.fromhex(
            "83e78001010202029a4f056ae6e5aa000a0004000902d100070104000c00060007000696f76ae6e5"
            "aa000b04cb096c00b604c40989050a76ee6ae6e5aa0004162e6ae6e5aa606c6ae6e5aa00043f4760"
            "00c11a3c803de260004a9f720a4947df494a78ac70c588542fc510472c45bccde093766ae6e5aa00"
            "040200fdfd01fd010001eabd3332608dc224"
        ),
        received_at=datetime(2026, 11, 1, 7, 9, 31, tzinfo=UTC),
        observation=15335097,
    ),
    3: RecordedFrame(
        frame=bytes.fromhex(
            "83e78001010301029a76ee6ae525e50001010191000000000000000200069cddaa6b6ae525e50001"
            "0000000000000015001500150582c76ae525e5000141e10000418b00004186000041890000418300"
            "00416200007ebd6ae525e50005000000000000e0896ae525e500051a0ee9e800002580f2076ae525"
            "e5000501a4ff8a0c46020001ff8c0ddb6c6ae525e500051a0ee9e800000960c4dad978ef1be724"
        ),
        received_at=datetime(2026, 10, 30, 23, 19, 3, tzinfo=UTC),
        observation=15323519,
    ),
    5: RecordedFrame(
        frame=bytes.fromhex(
            "83e78001010501029a4f056ae525ad000a000000000d1913a313ac00000170000000000195000001"
            "010100000000000000010000122600069d1c0001000000000004000c0007000000030000000096f7"
            "6ae525ad000b020904040083020a040d021c0a0a09fe0a0309f50a230a233fa901b001aa01af020a"
            "800a800a800a800a800a800000000100002b6500069d1d0001fb945df00ce561a7"
        ),
        received_at=datetime(2026, 10, 30, 23, 18, 8, tzinfo=UTC),
        observation=15323519,
    ),
    7: RecordedFrame(
        frame=bytes.fromhex(
            "83e78001010701029a606c6ad9874800044374aaf6c1ac97a94360db87c2ac0000c2ac000042ac00"
            "0093766ad9874800043f1819d53f58c9fd3e0d5cd2bf2082a03e99e51fc2a0000042a00000c2a000"
            "00019b856ad987480004be761e6e3e13a4613f6a895a3e92b38dbdbd9a6bbd642ce43b3137e23f7e"
            "8018c35ca9efc47b31d64353ab2244858ccd45621000c48a86664512c80000000000be860a850000"
            "0000b68486363828b846b7d7f6f2"
        ),
        received_at=datetime(2026, 10, 22, 3, 47, 20, tzinfo=UTC),
        # Submitted by its station, KK7IGS-RR, straight to SatNOGS DB: no observation.
        observation=0,
    ),
    11: RecordedFrame(
        frame=bytes.fromhex(
            "89e78001010b01029a606c6ae482880004c31879eb430774f043a46d494195800001000000000000"
            "0000000000003f80000040000000000000003bfffe00010000ffff0002fffdbda64000bdec2000bd"
            "ec800041e2c800010000000000000000000000000000000000000000000000000000000000000000"
            "00000000000000000000000000000000000000000000000000000000000000004152800000000000"
            "00ca5c17aa4a82343d4a60586dc4beb58445840556c5c6fddc0000000001040400000000ba25fe83"
            "9ac7efa7"
        ),
        received_at=datetime(2026, 10, 30, 11, 42, 5, tzinfo=UTC),
        observation=15318639,
    ),
}

CATSAT_ELEMENT_SET = {
    "OBJECT_NAME": "CATSAT",
    "OBJECT_ID": "2024-125J",
    "EPOCH": "2026-11-01T03:55:15.765024",
    "MEAN_MOTION": 15.8843257,
    "ECCENTRICITY": 0.00093604,
    "INCLINATION": 97.1784,
    "RA_OF_ASC_NODE": 161.4885,
    "ARG_OF_PERICENTER": 36.0084,
    "MEAN_ANOMALY": 324.1817,
    "EPHEMERIS_TYPE": 0,
    "CLASSIFICATION_TYPE": "U",
    "NORAD_CAT_ID": 60246,
    "ELEMENT_SET_NO": 999,
    "REV_AT_EPOCH": 12887,
    "BSTAR": 0.0013375205,
    "MEAN_MOTION_DOT": 0.00368338,
    "MEAN_MOTION_DDOT": 5.1254144e-05,
}
"""CatSat's element set as CelesTrak gave it on 2026-11-01: low, about 340 km up, and decaying."""

CATSAT_ELEMENT_SET_2_NOV = {
    "OBJECT_NAME": "CATSAT",
    "OBJECT_ID": "2024-125J",
    "EPOCH": "2026-11-02T08:38:28.529088",
    "MEAN_MOTION": 15.89168264,
    "ECCENTRICITY": 0.0008831,
    "INCLINATION": 97.1771,
    "RA_OF_ASC_NODE": 162.7507,
    "ARG_OF_PERICENTER": 31.7655,
    "MEAN_ANOMALY": 328.4149,
    "EPHEMERIS_TYPE": 0,
    "CLASSIFICATION_TYPE": "U",
    "NORAD_CAT_ID": 60246,
    "ELEMENT_SET_NO": 999,
    "REV_AT_EPOCH": 12906,
    "BSTAR": 0.00096494,
    "MEAN_MOTION_DOT": 0.0027543,
    "MEAN_MOTION_DDOT": 2.9381e-05,
}
"""CatSat's next element set, given by CelesTrak on 2026-11-02 to the sign-off's stretch."""

ECLIPSE_BEACONS: list[RecordedFrame] = [
    RecordedFrame(
        # Type 5, 50 s before the 1 Nov element set's eclipse entry: full sunlight.
        frame=bytes.fromhex(
            "83e78001010501029a4f056ad8416c000a000000000d1913a313ac000001700000000001a4000001"
            "010100000000000000010000113d0000aeea0001000000000004000c0007000000030000000096f7"
            "6ad8416c000b02130435000e021d04270226150f14cc14f2152a152415423fa901ce01c901d10215"
            "50155015501550155015500000000100002a270000aeeb00010adbb4e52b1bdf8b"
        ),
        received_at=datetime(2026, 10, 21, 4, 36, 59, tzinfo=UTC),
        observation=15244542,
    ),
    RecordedFrame(
        # Type 5, 337 s before the 1 Nov element set's eclipse exit: only the inputs' offsets.
        frame=bytes.fromhex(
            "83e78001010501029a4f056ad70721000a000000000d1913a3139d00000170000000000136000001"
            "0101000000000000000100001131000012630001000000000004000b0007000000030000000096f7"
            "6ad70721000b0008000f000d000e000b000f013f0157013e013e015a016a3e31012c012a012c021e"
            "c41ec416c91ec41ec416c90000000100002a18000012640001ed434f54"
        ),
        received_at=datetime(2026, 10, 20, 6, 16, 4, tzinfo=UTC),
        observation=15244536,
    ),
]
"""The two type 5 beacons of the sign-off's stretch nearest an eclipse edge, either side of it."""
