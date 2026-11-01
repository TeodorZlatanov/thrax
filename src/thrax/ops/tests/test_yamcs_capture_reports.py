"""The ops service reads the payload's reports from the real Yamcs: `./manage.py test-yamcs`.

The recorded reports go to the thrax-test instance, which archives each once: a later run finds
them already there.
"""

import os
import socket
import time
from datetime import UTC, datetime, timedelta

import pytest

from thrax.ops.images import CAPTURE_REPORT, FILE_LIST, file_lists, reported_image
from thrax.ops.tests.recorded_frames import (
    CAPTURE_REPORT_FRAME,
    CAPTURE_REPORT_WITH_RATE_ERROR_FRAME,
    FILE_LIST_FRAME,
)
from thrax.ops.yamcs_client import ArchivedPacket, YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
YAMCS_FRAMES = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10017)
TAKEN_AT = datetime(2019, 6, 1, 12, tzinfo=UTC)
TAKEN_WITH_RATE_ERROR_AT = datetime(2019, 6, 1, 12, 2, tzinfo=UTC)
LISTED_AT = datetime(2019, 6, 1, 12, 1, tzinfo=UTC)
YAMCS = YamcsClient(YAMCS_URL, instance="thrax-test")


def archived_once(frame: bytes, name: str, at: datetime) -> ArchivedPacket:
    """Send `frame`, and return its packet of container `name` once Yamcs has archived it."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(frame, YAMCS_FRAMES)
    deadline = time.monotonic() + 15
    while not (
        ours := [
            each
            for each in YAMCS.packets_since(name, at) or []
            # Yamcs reads the packet's time a millisecond late.
            if abs(each.generated_at - at) < timedelta(seconds=1)
        ]
    ):
        assert time.monotonic() < deadline, f"The {name} packet never reached the archive"
        time.sleep(0.5)
    return ours[0]


def test_a_capture_report_lists_and_extracts_into_its_image():
    packet = archived_once(CAPTURE_REPORT_FRAME, CAPTURE_REPORT, TAKEN_AT)
    values = YAMCS.extract(CAPTURE_REPORT, packet)

    assert values is not None
    image = reported_image(packet, values)
    assert (image.file_name, image.size_bytes, image.adcs_mode) == (
        "IMG-000042-ALL",
        200_000_000,
        "NADIR",
    )
    assert (image.latitude_deg, image.longitude_deg) == pytest.approx((42.7, 23.32), abs=1e-4)
    # Recorded before the report carried the off-nadir angle: the shorter layout still reads.
    assert image.off_nadir_deg is None
    assert image.rate_error_deg_s is None


def test_a_capture_report_with_its_rate_error_extracts_into_its_image():
    packet = archived_once(
        CAPTURE_REPORT_WITH_RATE_ERROR_FRAME, CAPTURE_REPORT, TAKEN_WITH_RATE_ERROR_AT
    )
    values = YAMCS.extract(CAPTURE_REPORT, packet)

    assert values is not None
    image = reported_image(packet, values)
    assert (image.file_name, image.adcs_mode) == ("IMG-000043-PAN", "TARGET")
    assert image.off_nadir_deg == pytest.approx(12.3, abs=1e-4)
    assert image.rate_error_deg_s == pytest.approx(0.012, abs=1e-6)


def test_a_file_list_extracts_into_its_images():
    packet = archived_once(FILE_LIST_FRAME, FILE_LIST, LISTED_AT)
    values = YAMCS.extract(FILE_LIST, packet)

    assert values is not None
    [listed] = file_lists([(packet, values)])
    assert [(image.file_name, image.size_bytes) for image in listed.images] == [
        ("IMG-000003-PAN", 25_000_000),
        ("IMG-000004-ALL", 200_000_000),
    ]
    assert listed.images[0].captured_at == datetime(2026, 10, 31, 14, 3, tzinfo=UTC)
