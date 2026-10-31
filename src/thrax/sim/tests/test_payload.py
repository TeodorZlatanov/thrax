import json
import struct
from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.payload import CAPTURE_REPORT, PAYLOAD_SERVICE, Bands, file_name
from thrax.sim.onboard.software import FailureReason, OnboardSoftware
from thrax.sim.onboard_state import STATE_FILE_NAME, OnboardState, OnboardStateStore
from thrax.sim.tests.onboard import COLD, TUMBLING, Charged, onboard_software
from thrax.sim.tests.recorded_payload import (
    IMG_CAPTURE_ALL,
    IMG_CAPTURE_PAN,
    TIME_TAGGED_IMG_CAPTURE_PAN,
    TIME_TAGGED_IMG_CAPTURE_PAN_AT,
)
from thrax.sim.tests.recorded_ping import RECORDED_PING_FRAME, with_packet

AT = datetime(2026, 10, 31, 14, 2, tzinfo=UTC)
SECOND = timedelta(seconds=1)
CAPTURE_REPORT_LAYOUT = struct.Struct(">IBIBffffffB")


class Sofia:
    """Where -Z meets the ground over Sofia, on a southbound pass."""

    latitude_deg = 42.70
    longitude_deg = 23.32
    slant_range_km = 512.0
    heading_deg = 192.5


class LookingDown(Charged):
    """Readings with -Z on the ground, turning slowly."""

    imager_sight = Sofia()
    body_rate_rad_s = (0.0, 0.0011, 0.0)


def captured(software: OnboardSoftware, at: datetime, readings=None, seconds: int = 4) -> None:
    """Tick `software` from `at` for `seconds`, long enough for a scene to finish."""
    for second in range(seconds):
        software.tick(at + second * SECOND, readings or LookingDown())


def capture_reports(software: OnboardSoftware) -> list[tuple]:
    return [
        (report.onboard_time, *CAPTURE_REPORT_LAYOUT.unpack(report.source_data))
        for report in software.take_reports(10_000)
        if (report.service, report.subtype) == (PAYLOAD_SERVICE, CAPTURE_REPORT)
    ]


def test_img_capture_pan_keeps_a_25_mb_image_where_minus_z_looked_and_reports_it():
    software = onboard_software()
    software.receive(IMG_CAPTURE_PAN, AT)

    captured(software, AT + SECOND)

    [image] = software.state.payload_store
    assert (image.number, image.bands, image.size_bytes) == (1, Bands.PAN, 25_000_000)
    assert image.sight is not None and image.sight.latitude_deg == pytest.approx(42.70)
    [report] = capture_reports(software)
    taken_at, number, bands, size, on_earth, lat, lon, slant, heading, rate, _, mode = report
    assert (taken_at, number, bands, size, on_earth) == (AT + SECOND, 1, 1, 25_000_000, 1)
    assert (lat, lon, slant, heading) == pytest.approx((42.70, 23.32, 512.0, 192.5), abs=1e-3)
    assert rate == pytest.approx(0.063, abs=1e-3)
    assert mode == AdcsMode.SUN


def test_img_capture_all_is_200_mb_and_each_image_takes_the_next_number():
    software = onboard_software()
    software.receive(IMG_CAPTURE_ALL, AT)
    captured(software, AT + SECOND)
    software.receive(IMG_CAPTURE_PAN, AT + 10 * SECOND)
    captured(software, AT + 11 * SECOND)

    images = software.state.payload_store
    assert [(image.number, image.size_bytes) for image in images] == [
        (1, 200_000_000),
        (2, 25_000_000),
    ]
    assert [file_name(image.number, image.bands) for image in images] == [
        "IMG-000001-ALL",
        "IMG-000002-PAN",
    ]


def test_the_scene_takes_3_seconds_before_the_image_is_kept():
    software = onboard_software()
    software.receive(IMG_CAPTURE_PAN, AT)

    captured(software, AT + SECOND, seconds=3)
    assert software.state.payload_store == ()

    captured(software, AT + 4 * SECOND, seconds=1)
    assert len(software.state.payload_store) == 1


def test_a_capture_pointed_off_the_earth_is_kept_with_no_footprint():
    software = onboard_software()
    software.receive(IMG_CAPTURE_PAN, AT)

    captured(software, AT + SECOND, Charged())

    [image] = software.state.payload_store
    assert image.sight is None
    [(_, _, _, _, on_earth, lat, lon, slant, heading, _, _, _)] = capture_reports(software)
    assert (on_earth, lat, lon, slant, heading) == (0, 0, 0, 0, 0)


@pytest.mark.parametrize("value", [0, 3])
def test_an_unknown_bands_value_is_refused(value):
    packet = bytearray(IMG_CAPTURE_PAN[5:-2])
    packet[13] = value
    software = onboard_software()

    software.receive(with_packet(IMG_CAPTURE_PAN, bytes(packet)), AT)

    failures = [
        report.source_data[-1] for report in software.take_reports(10_000) if report.subtype == 2
    ]
    assert failures == [FailureReason.ARGUMENT_OUT_OF_RANGE]


def test_a_time_tagged_capture_runs_at_its_time_and_its_report_waits_for_the_ground():
    software = onboard_software()
    software.receive(
        TIME_TAGGED_IMG_CAPTURE_PAN, TIME_TAGGED_IMG_CAPTURE_PAN_AT - timedelta(hours=1)
    )
    software.take_reports(10_000)

    captured(software, TIME_TAGGED_IMG_CAPTURE_PAN_AT, seconds=5)

    assert len(software.state.payload_store) == 1
    assert capture_reports(software) == []
    software.receive(RECORDED_PING_FRAME, TIME_TAGGED_IMG_CAPTURE_PAN_AT + timedelta(minutes=30))
    [(taken_at, number, *_)] = capture_reports(software)
    assert (taken_at, number) == (TIME_TAGGED_IMG_CAPTURE_PAN_AT, 1)


def test_the_payload_store_and_the_next_number_are_saved_and_loaded_unchanged(tmp_path):
    software = onboard_software()
    software.receive(IMG_CAPTURE_PAN, AT)
    captured(software, AT + SECOND)
    software.receive(IMG_CAPTURE_ALL, AT + 10 * SECOND)
    captured(software, AT + 11 * SECOND, Charged())
    store = OnboardStateStore(tmp_path)

    store.save(
        OnboardState(energy_wh=50.0, at=AT, frames_sent=3, packets_sent=9, software=software.state)
    )

    loaded = store.load_or_start_full(
        AT, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    ).software
    assert loaded.payload_store == software.state.payload_store
    assert loaded.next_image_number == 3


def test_a_state_file_from_before_the_payload_loads_with_no_images(tmp_path):
    store = OnboardStateStore(tmp_path)
    store.save(OnboardState(energy_wh=50.0, at=AT, frames_sent=3, packets_sent=9))
    saved = json.loads((tmp_path / STATE_FILE_NAME).read_text())
    for key in ("payload_store", "next_image_number"):
        del saved["software"][key]
    (tmp_path / STATE_FILE_NAME).write_text(json.dumps(saved))

    loaded = store.load_or_start_full(
        AT, full_energy_wh=99.0, first_attitude=TUMBLING, first_temperatures=COLD
    ).software

    assert (loaded.payload_store, loaded.next_image_number) == ((), 1)
