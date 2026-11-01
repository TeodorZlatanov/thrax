"""The payload's reports against the real Yamcs and the XTCE database: `./manage.py test-yamcs`."""

import socket
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from thrax.sim.ccsds import tm_frame
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.payload import (
    CAPTURE_REPORT,
    FILE_LIST_REPORT,
    PAYLOAD_SERVICE,
    Bands,
    ImageRecord,
    SeenGround,
    capture_report,
    file_list_reports,
)
from thrax.sim.onboard.software import Report
from thrax.sim.tests.onboard import onboard_software
from thrax.sim.tests.test_yamcs_commanding import (
    COMMANDS_FROM_YAMCS,
    downlink,
    history_once,
    send_command,
)
from thrax.sim.tests.test_yamcs_decoding import archived, engineering_value, send

pytestmark = pytest.mark.yamcs


@pytest.fixture
def uplink() -> Iterator[socket.socket]:
    """Where the thrax-test instance's TC Frames arrive."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(COMMANDS_FROM_YAMCS)
        receiver.settimeout(5)
        yield receiver


@pytest.fixture
def captured_at() -> datetime:
    """A whole second in 2021 that no earlier run used, apart from the Housekeeping tests' 2020."""
    return datetime(2021, 1, 1, tzinfo=UTC) + timedelta(seconds=int(time.time()) % 31_000_000)


def sent(record: ImageRecord) -> None:
    report = Report(PAYLOAD_SERVICE, CAPTURE_REPORT, capture_report(record), record.taken_at)
    send(tm_frame([report.packet(9)], master_count=9, virtual_count=9))


def test_a_capture_report_decodes_into_the_images_figures(captured_at):
    sent(
        ImageRecord(
            number=42,
            taken_at=captured_at,
            bands=Bands.ALL,
            size_bytes=200_000_000,
            sight=SeenGround(
                latitude_deg=42.7, longitude_deg=23.32, slant_range_km=512.5, heading_deg=192.25
            ),
            body_rate_deg_s=0.0625,
            pointing_error_deg=0.5,
            adcs_mode=AdcsMode.TARGET,
            off_nadir_deg=21.5,
        )
    )

    values = {
        name: engineering_value(sample)
        for name in (
            "IMAGE_NUMBER",
            "IMAGE_BANDS",
            "IMAGE_SIZE",
            "IMAGE_ON_EARTH",
            "IMAGE_LAT",
            "IMAGE_LON",
            "IMAGE_RANGE",
            "IMAGE_HEADING",
            "IMAGE_RATE",
            "IMAGE_POINT_ERR",
            "IMAGE_ADCS_MODE",
            "IMAGE_OFF_NADIR",
        )
        if (sample := archived(name, captured_at)) is not None
    }
    assert values == {
        "IMAGE_NUMBER": 42,
        "IMAGE_BANDS": "ALL",
        "IMAGE_SIZE": 200_000_000,
        "IMAGE_ON_EARTH": "ON_EARTH",
        "IMAGE_LAT": pytest.approx(42.7, abs=1e-4),
        "IMAGE_LON": pytest.approx(23.32, abs=1e-4),
        "IMAGE_RANGE": pytest.approx(512.5),
        "IMAGE_HEADING": pytest.approx(192.25),
        "IMAGE_RATE": pytest.approx(0.0625),
        "IMAGE_POINT_ERR": pytest.approx(0.5),
        "IMAGE_ADCS_MODE": "TARGET",
        "IMAGE_OFF_NADIR": pytest.approx(21.5),
    }


def test_a_capture_off_the_earth_says_so(captured_at):
    utc = captured_at + timedelta(seconds=30)
    sent(
        ImageRecord(
            number=7,
            taken_at=utc,
            bands=Bands.PAN,
            size_bytes=25_000_000,
            sight=None,
            body_rate_deg_s=0.0,
            pointing_error_deg=1.5,
            adcs_mode=AdcsMode.SUN,
        )
    )

    on_earth = archived("IMAGE_ON_EARTH", utc)
    assert on_earth is not None and engineering_value(on_earth) == "OFF_EARTH"


def test_a_file_list_report_decodes_into_its_images(captured_at):
    utc = captured_at + timedelta(seconds=60)
    images = tuple(
        ImageRecord(
            number=number,
            taken_at=datetime(2026, 10, 31, 14, number, tzinfo=UTC),
            bands=Bands.PAN if number % 2 else Bands.ALL,
            size_bytes=25_000_000 if number % 2 else 200_000_000,
            sight=None,
            body_rate_deg_s=0.0,
            pointing_error_deg=0.0,
            adcs_mode=AdcsMode.NADIR,
        )
        for number in (3, 4)
    )
    [part] = file_list_reports(images)
    report = Report(PAYLOAD_SERVICE, FILE_LIST_REPORT, part, utc)
    send(tm_frame([report.packet(11)], master_count=11, virtual_count=11))

    count = archived("FILE_LIST_COUNT", utc)
    entries = archived("FILE_LIST_ENTRIES", utc)
    assert count is not None and engineering_value(count) == 2
    assert entries is not None
    members = [
        dict(
            zip(
                element["aggregateValue"]["name"],
                [
                    next(v for k, v in value.items() if k != "type")
                    for value in element["aggregateValue"]["value"]
                ],
                strict=True,
            )
        )
        for element in entries["engValue"]["arrayValue"]
    ]
    assert [(m["number"], m["bands"], int(m["size"])) for m in members] == [
        (3, "PAN", 25_000_000),
        (4, "ALL", 200_000_000),
    ]


def test_payload_delete_of_an_image_not_onboard_fails_with_its_reason(uplink):
    command_id = send_command("PAYLOAD_DELETE", {"image_number": 42})
    frame, _ = uplink.recvfrom(2048)
    software = onboard_software()
    software.receive(frame, datetime.now(UTC))
    downlink(software)

    attributes = history_once(command_id, "Verifier_Acceptance_Status")

    assert attributes["Verifier_Acceptance_Status"] == "NOK"
    assert attributes["Verifier_Acceptance_Message"] == "no such Image onboard"
