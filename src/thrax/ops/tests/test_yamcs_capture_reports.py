"""The ops service reads capture reports from the real Yamcs: `./manage.py test-yamcs`.

The recorded capture report goes to the thrax-test instance, which archives it once: a later run
finds it already there.
"""

import os
import socket
import time
from datetime import UTC, datetime, timedelta

import pytest

from thrax.ops.images import CAPTURE_REPORT, reported_image
from thrax.ops.tests.recorded_frames import CAPTURE_REPORT_FRAME
from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
YAMCS_FRAMES = (os.environ.get("THRAX_YAMCS_HOST", "localhost"), 10017)
TAKEN_AT = datetime(2019, 6, 1, 12, tzinfo=UTC)


def test_a_capture_report_lists_and_extracts_into_its_image():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.sendto(CAPTURE_REPORT_FRAME, YAMCS_FRAMES)
    yamcs = YamcsClient(YAMCS_URL, instance="thrax-test")
    deadline = time.monotonic() + 15
    while not (
        ours := [
            each
            for each in yamcs.packets_since(CAPTURE_REPORT, TAKEN_AT) or []
            # Yamcs reads the packet's time a millisecond late.
            if abs(each.generated_at - TAKEN_AT) < timedelta(seconds=1)
        ]
    ):
        assert time.monotonic() < deadline, "The capture report never reached the archive"
        time.sleep(0.5)

    [packet] = ours
    values = yamcs.extract(CAPTURE_REPORT, packet)

    assert values is not None
    image = reported_image(packet, values)
    assert (image.file_name, image.size_bytes, image.adcs_mode) == (
        "IMG-000042-ALL",
        200_000_000,
        "NADIR",
    )
    assert (image.latitude_deg, image.longitude_deg) == pytest.approx((42.7, 23.32), abs=1e-4)
