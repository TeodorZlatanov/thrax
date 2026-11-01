"""CatSat's Frames through the real Yamcs: `./manage.py test-yamcs`.

Each recorded Frame goes to the thrax-replay-test instance as the replay service sends it, behind
its SatNOGS reception time, and must decode through CatSat's spacecraft database to what the
SatNOGS project's own decoder gives for the same bytes. The instance archives each Frame once: a
later run finds them already there.
"""

import os
import socket
import struct
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import httpx2
import pytest
from satnogsdecoders import decoder
from satnogsdecoders.decoder.catsat import Catsat

from thrax.replay.opening import YamcsReplayArchive
from thrax.replay.satnogs import HeardFrame
from thrax.replay.tests.recorded_catsat import CATSAT_FRAMES, RecordedFrame

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
CATSAT_IN = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10041)
INSTANCE = "thrax-replay-test"

# Each of CatSat's parameters in the database, the decoder's field it must equal, and how the
# database's engineering value is scaled from the decoder's raw one.
SAME_AS_DECODER: dict[str, tuple[str, float]] = {
    "OBC_TEMP_MCU": ("obc_temp_mcu", 0.1),
    "OBC_BOOT_CNT": ("obc_boot_cnt", 1),
    "OBC_CLOCK": ("obc_clock", 1),
    "BPX_VBATT": ("batt_vbatt", 0.001),
    "BPX_TEMP": ("batt_temp_0", 1),
    "P60_BOOT_CNT": ("p60_boot_cnt", 1),
    "P60_BATT_MODE": ("p60_batt_mode", 1),
    "P60_BATT_V": ("p60_batt_v", 0.001),
    "P60_BATT_C": ("p60_batt_c", 1),
    "ADCS_BOOT_CNT": ("adcs_boot_cnt", 1),
    "ACS_MODE": ("acs_mode", 1),
    "BATT_TEMP_2": ("batt_temp_1", 1),
    "BATT_TEMP_3": ("batt_temp_2", 1),
    "BATT_TEMP_4": ("batt_temp_3", 1),
    "MET_CAM_TEMP": ("sat_temps_met_cam", 1),
    "HD_CAM_TEMP": ("sat_temps_hd_cam", 1),
    **{f"ACU_CIN_{index}": (f"acu_cin_{index}", 1) for index in range(6)},
    **{f"ACU_VIN_{index}": (f"acu_vin_{index}", 0.001) for index in range(6)},
    "BDOT_RATE_1": ("bdot_rate_filter1", 1),
    "BDOT_RATE_2": ("bdot_rate_filter2", 1),
    **{
        f"SUNS_{side}": (f"suns_{side.lower()}", 1)
        for side in ("XNEG", "YNEG", "XPOS", "YPOS", "ZPOS")
    },
}


def send(frame: bytes, received_at: datetime) -> None:
    """Send `frame` to the instance as the replay service does: behind its reception time."""
    prefix = struct.pack(">q", int(received_at.timestamp() * 1000))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(prefix + frame, CATSAT_IN)


def onboard_time(frame: bytes) -> datetime:
    """The beacon's own Unix seconds, in its first element header at octet 11."""
    return datetime.fromtimestamp(struct.unpack(">I", frame[11:15])[0], tz=UTC)


def archived(name: str, generated_at: datetime) -> dict:
    """The archived packet of container `name` generated at `generated_at`, once Yamcs has it."""
    deadline = time.monotonic() + 15
    while True:
        response = httpx2.get(
            f"{YAMCS_URL}/api/archive/{INSTANCE}/packets",
            params={
                "name": name,
                "start": (generated_at - timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
                "stop": (generated_at + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"),
            },
            timeout=10,
        )
        response.raise_for_status()
        packets = response.json().get("packet", [])
        if packets:
            return packets[0]
        assert time.monotonic() < deadline, f"no {name} packet at {generated_at}"
        time.sleep(0.5)


def plain(value: dict) -> object:
    """A Yamcs engineering value as Python: whichever of its fields holds the value."""
    return next(field for key, field in value.items() if key != "type")


def extracted(name: str, packet: dict) -> dict[str, object]:
    url = (
        f"{YAMCS_URL}/api/archive/{INSTANCE}/packets/{quote(name, safe='')}/"
        f"{packet['generationTime']}/{packet['sequenceNumber']}:extract"
    )
    response = httpx2.get(url, timeout=10)
    response.raise_for_status()
    return {
        value["parameter"]["name"]: plain(value["engValue"])
        for value in response.json().get("parameterValues", [])
    }


@pytest.mark.parametrize("beacon_type", sorted(CATSAT_FRAMES))
def test_each_beacon_decodes_to_what_satnogs_decoders_gives(beacon_type):
    recorded: RecordedFrame = CATSAT_FRAMES[beacon_type]
    name = f"/CATSAT/beacon_{beacon_type}"
    reference = decoder.get_fields(Catsat.from_bytes(recorded.frame))

    send(recorded.frame, recorded.received_at)
    packet = archived(name, onboard_time(recorded.frame))
    values = extracted(name, packet)

    # Every parameter whose field this beacon carries must be there, and equal the decoder's.
    expected = {
        parameter: (field, scale)
        for parameter, (field, scale) in SAME_AS_DECODER.items()
        if field in reference
    }
    assert expected, f"beacon type {beacon_type} carries no CatSat parameter"
    for parameter, (field, scale) in expected.items():
        assert parameter in values, parameter
        if isinstance(reference[field], str):
            assert str(values[parameter]) == reference[field].upper(), parameter
        else:
            assert values[parameter] == pytest.approx(reference[field] * scale, rel=1e-6), parameter


def test_a_beacon_is_filed_at_its_onboard_time_and_received_at_satnogs_time():
    recorded = CATSAT_FRAMES[1]

    send(recorded.frame, recorded.received_at)
    packet = archived("/CATSAT/beacon_1", onboard_time(recorded.frame))

    generated = datetime.fromisoformat(packet["generationTime"])
    received = datetime.fromisoformat(packet["receptionTime"])
    assert generated == onboard_time(recorded.frame)
    assert received == recorded.received_at


def test_a_beacon_type_not_decoded_gives_no_catsat_parameter():
    # Beacon type 6 (deployment) is a real type the database leaves out; this is a type 2 Frame
    # relabelled, a year earlier so its onboard time is its own.
    frame = bytearray(CATSAT_FRAMES[2].frame)
    frame[5] = 6
    earlier = struct.unpack(">I", frame[11:15])[0] - 365 * 86_400
    frame[11:15] = struct.pack(">I", earlier)

    send(bytes(frame), CATSAT_FRAMES[2].received_at - timedelta(days=365))
    packet = archived("/CATSAT/beacon", onboard_time(bytes(frame)))

    assert set(extracted("/CATSAT/beacon", packet)) <= {
        "CSP_HEADER",
        "PROTOCOL_VERSION",
        "BEACON_TYPE",
        "BEACON_VERSION",
        "SATELLITE_ID",
    }


def test_the_instance_has_no_command_link():
    response = httpx2.get(f"{YAMCS_URL}/api/links/{INSTANCE}", timeout=10)
    response.raise_for_status()

    assert [link["type"] for link in response.json()["links"]] == ["org.yamcs.tctm.UdpTmDataLink"]


def test_opening_a_stretch_clears_the_instance_and_lands_every_frame_in_its_archive():
    archive = YamcsReplayArchive(YAMCS_URL, INSTANCE, CATSAT_IN)
    frames = [
        HeardFrame(
            frame=recorded.frame,
            received_at=recorded.received_at,
            observation_id=recorded.observation,
            observer="KB9JHU-EM69uf",
        )
        for recorded in sorted(CATSAT_FRAMES.values(), key=lambda each: each.received_at)
    ]

    archive.clear()
    archive.send(frames, time.sleep)

    for recorded in frames:
        beacon_type = recorded.frame[5]
        archived(f"/CATSAT/beacon_{beacon_type}", onboard_time(recorded.frame))
