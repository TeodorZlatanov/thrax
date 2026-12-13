"""The Simulator's encoder against the real Yamcs and the XTCE database: `./manage.py test-yamcs`.

Frames go to the thrax-test instance's UDP link and are read back from that instance alone, so the
app's thrax instance never sees them. They are timed in 2020, and each run picks its own second in
that year, because Yamcs ignores a packet it has already archived.
"""

import os
import socket
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.sim.ccsds import DUMP_CHANNEL, LIVE_CHANNEL, tm_frame
from thrax.sim.housekeeping import (
    HeaterMode,
    HeaterState,
    Housekeeping,
    ImagerState,
    OnboardMode,
    SafeReason,
    ScheduleState,
    TransmitterState,
    housekeeping_packet,
)
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.tests.onboard import onboard_software
from thrax.sim.tests.recorded_schedule import SCHEDULE_LIST, TIME_TAGGED_PING, TIME_TAGGED_TX_OFF

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
YAMCS_INSTANCE = "thrax-test"
YAMCS_FRAMES = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10017)
ARCHIVE_WAIT_S = 15

SAMPLE = Housekeeping(
    state_of_charge_pct=87.25,
    battery_voltage_v=15.912,
    battery_current_a=-0.974,
    solar_input_w=38.4,
    solar_array_current_a=2.413,
    bus_load_w=15.5,
    mode=OnboardMode.NOMINAL,
    uptime_s=15_552_000,
    transmitter=TransmitterState.ON,
    transmit_power_dbm=30.0,
    packets_sent=4321,
    safe_reason=SafeReason.NONE,
    safe_since=None,
    interval_s=1,
    schedule_state=ScheduleState.ENABLED,
    store_count=4321,
    adcs_mode=AdcsMode.SUN,
    quaternion=(0.6, 0.0, -0.8, 0.0),
    body_rate_deg_s=(0.12, -0.05, 2.5),
    wheel_speed_rpm=(1234.0, -567.0, 3000.0),
    pointing_error_deg=0.37,
    sun_angle_deg=12.5,
    onboard_computer_load_w=0.4,
    adcs_load_w=1.75,
    uhf_radio_load_w=6.7,
    heater_load_w=1.0,
    battery_temperature_c=6.25,
    onboard_computer_temperature_c=-2.5,
    solar_array_temperature_c=-53.21,
    structure_temperature_c=4.07,
    heater_mode=HeaterMode.AUTO,
    heater=HeaterState.ON,
    imager=ImagerState.CAPTURING,
    payload_used_mb=3_225,
    payload_fill_pct=2.52,
    payload_files=40,
    sband_transmitter=TransmitterState.ON,
    sband_load_w=8.0,
    downlink_queue=3,
)
EXPECTED = {
    "BAT_SOC": 87.25,
    "BAT_V": 15.912,
    "BAT_I": -0.974,
    "SA_P": 38.4,
    "SA_I": 2.413,
    "BUS_P": 15.5,
    "OBC_MODE": "NOMINAL",
    "OBC_UPTIME": 15_552_000,
    "TX_STATE": "ON",
    "TX_POWER": 30.0,
    "HK_COUNT": 4321,
    "SAFE_REASON": "NONE",
    "HK_INTERVAL": 1,
    "SCHEDULE_STATE": "ENABLED",
    "STORE_COUNT": 4321,
    "ADCS_MODE": "SUN",
    "ATT_QW": 0.6,
    "ATT_QX": 0.0,
    "ATT_QY": -0.8,
    "ATT_QZ": 0.0,
    "RATE_X": 0.12,
    "RATE_Y": -0.05,
    "RATE_Z": 2.5,
    "RW_X": 1234.0,
    "RW_Y": -567.0,
    "RW_Z": 3000.0,
    "POINT_ERR": 0.37,
    "SUN_ANGLE": 12.5,
    "OBC_P": 0.4,
    "ADCS_P": 1.75,
    "UHF_P": 6.7,
    "HEATER_P": 1.0,
    "BAT_T": 6.25,
    "OBC_T": -2.5,
    "SA_T": -53.21,
    "STRUCT_T": 4.07,
    "HEATER_MODE": "AUTO",
    "HEATER_STATE": "ON",
    "IMAGER_STATE": "CAPTURING",
    "PAYLOAD_USED_MB": 3_225,
    "PAYLOAD_FILL_PCT": 2.52,
    "PAYLOAD_FILES": 40,
    "SBAND_TX": "ON",
    "SBAND_P": 8.0,
    "DOWNLINK_QUEUE": 3,
}


@pytest.fixture
def moment() -> datetime:
    """A whole second in 2020 that no earlier run used."""
    return datetime(2020, 1, 1, tzinfo=UTC) + timedelta(seconds=int(time.time()) % 31_000_000)


def send(frame: bytes) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(frame, YAMCS_FRAMES)


def frame_of(
    sample: Housekeeping, utc: datetime, count: int = 1, *, channel: int = LIVE_CHANNEL
) -> bytes:
    packet = housekeeping_packet(sample, sequence_count=count, utc=utc)
    return tm_frame([packet], master_count=count, virtual_count=count, virtual_channel=channel)


def archived(
    name: str, utc: datetime, *, wait_s: float = ARCHIVE_WAIT_S, source: str = "replay"
) -> dict | None:
    """Return the archived sample of BALKAN2/`name` generated at `utc`, waiting for it to land.

    `source` "replay" decodes the archived packets again; "ParameterArchive" reads the values the
    parameter archive has built, as the Telemetry plot does.
    """
    deadline = time.monotonic() + wait_s
    while True:
        response = httpx2.get(
            f"{YAMCS_URL}/api/archive/{YAMCS_INSTANCE}/parameters/BALKAN2/{name}",
            params={
                # Wide enough for Yamcs's millisecond rounding, narrow enough for one packet.
                "start": (utc - timedelta(milliseconds=500)).isoformat(),
                "stop": (utc + timedelta(milliseconds=500)).isoformat(),
                "source": source,
            },
            timeout=10,
        )
        # Yamcs 5.13 answers 500 when a replay this short ends before its processor has finished
        # starting ("Expected the service ReplayService to be RUNNING, but was TERMINATED").
        lost_race = source == "replay" and response.status_code == 500
        if not lost_race or time.monotonic() > deadline:
            response.raise_for_status()
            samples = response.json().get("parameter", [])
            if samples or time.monotonic() > deadline:
                return samples[0] if samples else None
        time.sleep(0.5)


def engineering_value(sample: dict) -> float | int | str:
    value = sample["engValue"]
    match value["type"]:
        case "FLOAT" | "DOUBLE":
            return value.get("floatValue", value.get("doubleValue"))
        case "UINT32" | "UINT64":
            return int(value.get("uint32Value", value.get("uint64Value")))
        case "ENUMERATED" | "STRING" | "TIMESTAMP":
            return value["stringValue"]
        case other:
            raise AssertionError(f"Unexpected value type {other}")


def test_every_housekeeping_value_decodes_through_the_xtce_database(moment):
    send(frame_of(SAMPLE, moment))

    battery = archived("BAT_SOC", moment)
    assert battery is not None
    # The CUC time counts GPS seconds, 18 s ahead of UTC; Yamcs must land on the UTC second.
    generated = datetime.fromisoformat(battery["generationTime"])
    assert abs(generated - moment) < timedelta(milliseconds=10)

    for name, expected in EXPECTED.items():
        sample = archived(name, moment)
        assert sample is not None, f"{name} was not archived"
        value = engineering_value(sample)
        if isinstance(expected, float):
            assert value == pytest.approx(expected, abs=0.001), name
        else:
            assert value == expected, name


def test_safe_mode_decodes_with_its_reason_start_and_interval(moment):
    utc = moment + timedelta(seconds=40)
    since = datetime(2026, 10, 29, 3, 14, tzinfo=UTC)
    safe = replace(
        SAMPLE,
        mode=OnboardMode.SAFE,
        safe_reason=SafeReason.LOW_CHARGE,
        safe_since=since,
        interval_s=10,
    )

    send(frame_of(safe, utc))

    values = {name: archived(name, utc) for name in ("OBC_MODE", "SAFE_REASON", "SAFE_SINCE")}
    assert {name: engineering_value(sample) for name, sample in values.items() if sample} == {
        "OBC_MODE": "SAFE",
        "SAFE_REASON": "LOW_CHARGE",
        "SAFE_SINCE": "2026-10-29T03:14:00.000Z",
    }
    interval = archived("HK_INTERVAL", utc)
    assert interval is not None
    assert engineering_value(interval) == 10


@pytest.mark.parametrize(
    ("state_of_charge", "limit_state"), [(30.0, "WARNING"), (10.0, "CRITICAL")]
)
def test_state_of_charge_limits(moment, state_of_charge, limit_state):
    utc = moment + timedelta(seconds=10 if limit_state == "WARNING" else 20)
    low = Housekeeping(**{**SAMPLE.__dict__, "state_of_charge_pct": state_of_charge})

    send(frame_of(low, utc))

    sample = archived("BAT_SOC", utc)
    assert sample is not None
    assert sample["monitoringResult"] == limit_state


@pytest.mark.parametrize(
    ("offset_s", "rpm", "limit_state"),
    [
        (60, 3000.0, None),
        (61, 5000.0, "WARNING"),
        (62, -5000.0, "WARNING"),
        (63, 6000.0, "CRITICAL"),
    ],
)
def test_wheel_speed_limits(moment, offset_s, rpm, limit_state):
    utc = moment + timedelta(seconds=offset_s)

    send(frame_of(replace(SAMPLE, wheel_speed_rpm=(0.0, rpm, 0.0)), utc))

    sample = archived("RW_Y", utc)
    assert sample is not None
    assert sample.get("monitoringResult", "IN_LIMITS") == (limit_state or "IN_LIMITS")


@pytest.mark.parametrize(
    ("offset_s", "mode", "limit_state"),
    [
        (64, AdcsMode.SUN, "WARNING"),
        (65, AdcsMode.NADIR, "WARNING"),
        (66, AdcsMode.DETUMBLE, None),
        (68, AdcsMode.TARGET, "WARNING"),
    ],
)
def test_the_pointing_error_warns_above_5_degrees_unless_detumbling(
    moment, offset_s, mode, limit_state
):
    utc = moment + timedelta(seconds=offset_s)

    send(frame_of(replace(SAMPLE, adcs_mode=mode, pointing_error_deg=40.0), utc))

    sample = archived("POINT_ERR", utc)
    assert sample is not None
    assert engineering_value(sample) == pytest.approx(40.0)
    assert sample.get("monitoringResult", "IN_LIMITS") == (limit_state or "IN_LIMITS")


def test_a_small_pointing_error_in_sun_is_in_limits(moment):
    utc = moment + timedelta(seconds=67)

    send(frame_of(SAMPLE, utc))

    sample = archived("POINT_ERR", utc)
    assert sample is not None
    assert sample.get("monitoringResult") == "IN_LIMITS"


@pytest.mark.parametrize(
    ("offset_s", "fill", "limit_state"),
    [(81, 50.0, "IN_LIMITS"), (83, 85.0, "WARNING"), (85, 97.5, "CRITICAL")],
)
def test_the_payload_store_fill_warns_above_80_and_alarms_above_95(
    moment, offset_s, fill, limit_state
):
    utc = moment + timedelta(seconds=offset_s)
    send(frame_of(replace(SAMPLE, payload_fill_pct=fill), utc))

    sample = archived("PAYLOAD_FILL_PCT", utc)
    assert sample is not None
    assert sample.get("monitoringResult", "IN_LIMITS") == limit_state


def test_a_frame_with_a_bad_crc_is_not_archived(moment):
    utc = moment + timedelta(seconds=30)
    frame = bytearray(frame_of(SAMPLE, utc))
    frame[25] ^= 0xFF

    send(bytes(frame))

    assert archived("BAT_SOC", utc, wait_s=5) is None


def test_archived_values_page_over_a_window(moment):
    """The plot reads a day of samples a page at a time, following Yamcs's continuation token."""
    first = moment + timedelta(seconds=40)
    sent = [first + timedelta(seconds=offset) for offset in range(5)]
    for count, utc in enumerate(sent, start=1):
        charged = replace(SAMPLE, state_of_charge_pct=80.0 + count)
        send(frame_of(charged, utc, count))
    assert archived("BAT_SOC", sent[-1]) is not None

    pages: list[list[dict]] = []
    token = None
    while len(pages) < 10:
        params = {
            "start": (first - timedelta(milliseconds=500)).isoformat(),
            "stop": (sent[-1] + timedelta(milliseconds=500)).isoformat(),
            "limit": 2,
            "order": "asc",
        }
        if token is not None:
            params["next"] = token
        response = httpx2.get(
            f"{YAMCS_URL}/api/archive/{YAMCS_INSTANCE}/parameters/BALKAN2/BAT_SOC",
            params=params,
            timeout=10,
        )
        response.raise_for_status()
        answer = response.json()
        pages.append(answer.get("parameter", []))
        token = answer.get("continuationToken")
        if token is None:
            break

    assert [len(page) for page in pages] == [2, 2, 1]
    values = [engineering_value(sample) for page in pages for sample in page]
    assert values == pytest.approx([81.0, 82.0, 83.0, 84.0, 85.0])


def test_the_spacecraft_database_gives_state_of_charges_alarm_ranges():
    # The Telemetry plot draws its limit lines from this answer's shape.
    answer = httpx2.get(
        f"{YAMCS_URL}/api/mdb/{YAMCS_INSTANCE}/parameters/BALKAN2/BAT_SOC", timeout=10
    )

    answer.raise_for_status()
    body = answer.json()
    assert body["qualifiedName"] == "/BALKAN2/BAT_SOC"
    assert body["type"]["defaultAlarm"]["staticAlarmRanges"] == [
        {"level": "WARNING", "minInclusive": 40.0},
        {"level": "CRITICAL", "minInclusive": 20.0},
    ]


@pytest.mark.parametrize("name", ["OBC_P", "ADCS_P", "UHF_P", "HEATER_P"])
def test_the_loads_by_subsystem_are_in_watts_with_no_limits(name):
    answer = httpx2.get(
        f"{YAMCS_URL}/api/mdb/{YAMCS_INSTANCE}/parameters/BALKAN2/{name}", timeout=10
    )

    answer.raise_for_status()
    parameter_type = answer.json()["type"]
    assert [unit["unit"] for unit in parameter_type["unitSet"]] == ["W"]
    assert "defaultAlarm" not in parameter_type


@pytest.mark.parametrize(
    ("name", "ranges"),
    [
        ("BAT_T", [("WARNING", 0.0, 45.0), ("CRITICAL", -20.0, 60.0)]),
        ("OBC_T", [("WARNING", -20.0, 75.0), ("CRITICAL", -30.0, 85.0)]),
        ("SA_T", [("WARNING", -80.0, 100.0), ("CRITICAL", -100.0, 120.0)]),
        ("STRUCT_T", [("WARNING", -40.0, 85.0)]),
    ],
)
def test_the_temperatures_are_in_celsius_with_their_units_ranges(name, ranges):
    answer = httpx2.get(
        f"{YAMCS_URL}/api/mdb/{YAMCS_INSTANCE}/parameters/BALKAN2/{name}", timeout=10
    )

    answer.raise_for_status()
    parameter_type = answer.json()["type"]
    assert [unit["unit"] for unit in parameter_type["unitSet"]] == ["degC"]
    assert [
        (r["level"], r["minInclusive"], r["maxInclusive"])
        for r in parameter_type["defaultAlarm"]["staticAlarmRanges"]
    ] == ranges


def test_the_schedule_list_report_decodes_into_its_entries(moment):
    utc = moment + timedelta(seconds=50)
    software = onboard_software()
    for frame in (TIME_TAGGED_PING, TIME_TAGGED_TX_OFF):
        software.receive(frame, datetime(2026, 10, 29, 13, 56, tzinfo=UTC))
    software.take_reports(10_000)
    software.receive(SCHEDULE_LIST, utc)
    [report] = [r for r in software.take_reports(10_000) if r.service == 11]
    send(tm_frame([report.packet(7)], master_count=7, virtual_count=7))

    count = archived("SCHEDULE_COUNT", utc)
    entries = archived("SCHEDULE_ENTRIES", utc)
    assert count is not None and engineering_value(count) == 2
    assert entries is not None
    members = [
        {
            name: int(next(v for k, v in value.items() if k != "type"))
            for name, value in zip(
                element["aggregateValue"]["name"],
                element["aggregateValue"]["value"],
                strict=True,
            )
        }
        for element in entries["engValue"]["arrayValue"]
    ]
    assert members == [
        {
            "release_seconds": 0x6AE389A0,
            "release_fraction": 0,
            "source_id": 0,
            "apid": 100,
            "sequence_count": 12,
        },
        {
            "release_seconds": 0x6AE38BF8,
            "release_fraction": 0x8000,
            "source_id": 0,
            "apid": 100,
            "sequence_count": 14,
        },
    ]


def realtime_value(name: str) -> float | int | str | None:
    """The realtime processor's current value of BALKAN2/`name`; None before its first sample."""
    response = httpx2.get(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/realtime/parameters/BALKAN2/{name}",
        timeout=10,
    )
    response.raise_for_status()
    sample = response.json()
    return engineering_value(sample) if "engValue" in sample else None


def test_a_dumped_packet_is_archived_at_its_own_time_and_leaves_the_live_values_alone(moment):
    live = replace(SAMPLE, state_of_charge_pct=71.5)
    send(frame_of(live, moment))
    assert archived("BAT_SOC", moment) is not None
    recorded_at = moment - timedelta(hours=3)

    send(frame_of(replace(SAMPLE, state_of_charge_pct=42.25), recorded_at, channel=DUMP_CHANNEL))

    dumped = archived("BAT_SOC", recorded_at)
    assert dumped is not None
    assert engineering_value(dumped) == 42.25
    assert realtime_value("BAT_SOC") == 71.5


def test_the_back_filler_puts_a_dumped_value_where_the_plot_reads(moment):
    recorded_at = moment - timedelta(hours=5)

    send(frame_of(replace(SAMPLE, bus_load_w=11.25), recorded_at, channel=DUMP_CHANNEL))

    dumped = archived("BUS_P", recorded_at, wait_s=40, source="ParameterArchive")
    assert dumped is not None
    assert engineering_value(dumped) == 11.25
