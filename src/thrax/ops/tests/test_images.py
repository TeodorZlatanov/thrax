"""The Image catalogue: each Image a capture report tells of, kept by mission."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.images import CAPTURE_REPORT, FILE_LIST
from thrax.ops.stations_client import InContact, SbandInContact
from thrax.ops.tests.fakes import (
    FakeFlightDynamics,
    FakeScenarioServices,
    FakeStations,
    FakeYamcs,
    NoStations,
)
from thrax.ops.yamcs_client import (
    ArchivedPacket,
    CommandRecord,
    FileTransfer,
    ReceivedValue,
    TransferState,
)

NOW = datetime(2026, 10, 31, 14, 30, tzinfo=UTC)
SCENARIO_NOW = datetime(2026, 10, 29, 23, 46, tzinfo=UTC)


def capture_report(
    number: int,
    at: datetime,
    *,
    bands: str = "PAN",
    on_earth: bool = True,
    off_nadir_deg: float | None = 0.25,
    rate_error_deg_s: float | None = 0.0125,
    adcs_mode: str = "NADIR",
    pointing_error_deg: float = 0.5,
    place: tuple[float, float] = (42.7, 23.32),
) -> tuple[ArchivedPacket, dict[str, object]]:
    """A capture report as Yamcs lists and extracts it; an older one lacks its last figures."""
    off_nadir = {} if off_nadir_deg is None else {"IMAGE_OFF_NADIR": off_nadir_deg}
    rate_error = {} if rate_error_deg_s is None else {"IMAGE_RATE_ERR": rate_error_deg_s}
    return (
        ArchivedPacket(generated_at=at, sequence_number=1000 + number),
        {
            "IMAGE_NUMBER": number,
            "IMAGE_BANDS": bands,
            "IMAGE_SIZE": 25_000_000 if bands == "PAN" else 200_000_000,
            "IMAGE_ON_EARTH": "ON_EARTH" if on_earth else "OFF_EARTH",
            "IMAGE_LAT": place[0] if on_earth else 0.0,
            "IMAGE_LON": place[1] if on_earth else 0.0,
            "IMAGE_RANGE": 512.5 if on_earth else 0.0,
            "IMAGE_HEADING": 192.25 if on_earth else 0.0,
            "IMAGE_RATE": 0.0625,
            "IMAGE_POINT_ERR": pointing_error_deg,
            "IMAGE_ADCS_MODE": adcs_mode,
            **off_nadir,
            **rate_error,
        },
    )


@pytest.fixture
def yamcs() -> FakeYamcs:
    return FakeYamcs(lambda: NOW)


@pytest.fixture
def run_yamcs() -> FakeYamcs:
    return FakeYamcs(lambda: SCENARIO_NOW)


def ops(database_url, yamcs, run_yamcs=None, services=None, stations=None) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=stations or NoStations(),
            flight_dynamics=FakeFlightDynamics(),
            yamcs=yamcs,
            now=lambda: NOW,
            scenario_services=services,
            scenario_yamcs=run_yamcs,
            scenario_stations=FakeStations(),
            scenario_flight_dynamics=FakeFlightDynamics(),
            scenario_every_s=3600,
            run_checks_every_s=0.02,
            images_every_s=0.02,
            resume_every_s=0.02,
        )
    )


def images_once(client: TestClient, count: int, mission: str = "live") -> list[dict]:
    """The catalogue, once it holds `count` Images or 3 s have passed."""
    deadline = time.monotonic() + 3
    while True:
        images = client.get("/images", params={"mission": mission}).json()
        if len(images) >= count or time.monotonic() > deadline:
            return images
        time.sleep(0.02)


def test_each_capture_report_adds_its_image_once_newest_first(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=3)),
            capture_report(2, NOW - timedelta(hours=1), bands="ALL"),
        ]
    }

    with ops(database_url, yamcs) as client:
        images = images_once(client, 2)
        time.sleep(0.1)
        again = client.get("/images").json()

    assert [image["file_name"] for image in images] == ["IMG-000002-ALL", "IMG-000001-PAN"]
    assert images[1] == {
        "number": 1,
        "file_name": "IMG-000001-PAN",
        "captured_at": "2026-10-31T11:30:00Z",
        "size_bytes": 25_000_000,
        "bands": "PAN",
        "latitude_deg": 42.7,
        "longitude_deg": 23.32,
        "slant_range_km": 512.5,
        "heading_deg": 192.25,
        "body_rate_deg_s": 0.0625,
        "pointing_error_deg": 0.5,
        "adcs_mode": "NADIR",
        "state": "onboard",
        "deleted_at": None,
        "downlinked_at": None,
        "bucket_object": None,
        "off_nadir_deg": 0.25,
        "rate_error_deg_s": 0.0125,
        "cloud_cover_pct": None,
        "beyond_off_nadir_limit": False,
        "blurred": False,
        "off_target": False,
        "too_dark": False,
        "sentinel_view": None,
    }
    assert again == images
    assert yamcs.extracted == 2


def test_an_image_reported_twice_is_one_image(database_url, yamcs):
    # An Image that waited for its turn is reported at once, and again at the next Command.
    twice = [capture_report(1, NOW - timedelta(hours=1)) for _ in range(2)]
    yamcs.packets = {CAPTURE_REPORT: [*twice, capture_report(2, NOW)]}

    with ops(database_url, yamcs) as client:
        images = images_once(client, 2)

    assert [image["number"] for image in images] == [2, 1]


def test_an_image_taken_beyond_30_degrees_off_nadir_is_flagged(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=2), off_nadir_deg=29.9),
            capture_report(2, NOW - timedelta(hours=1), off_nadir_deg=35.5),
            capture_report(3, NOW - timedelta(minutes=30), off_nadir_deg=None),
            capture_report(4, NOW, off_nadir_deg=95.0, on_earth=False),
        ]
    }

    with ops(database_url, yamcs) as client:
        images = images_once(client, 4)

    # Image 4 saw no ground: off target says so, not the limit as well.
    assert [
        (image["number"], image["off_nadir_deg"], image["beyond_off_nadir_limit"])
        for image in images
    ] == [(4, 95.0, False), (3, None, False), (2, 35.5, True), (1, 29.9, False)]


def test_an_image_taken_turning_faster_than_its_mode_wants_is_blurred(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=2), rate_error_deg_s=0.0499),
            capture_report(2, NOW - timedelta(hours=1), rate_error_deg_s=0.8),
            capture_report(3, NOW, rate_error_deg_s=None),
        ]
    }

    with ops(database_url, yamcs) as client:
        images = images_once(client, 3)

    # Image 3's report is from before the rate error: it can't be judged blurred.
    assert [(image["number"], image["rate_error_deg_s"], image["blurred"]) for image in images] == [
        (3, None, False),
        (2, 0.8, True),
        (1, 0.0499, False),
    ]


def test_an_image_not_aimed_at_its_ground_is_off_target(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=5), pointing_error_deg=0.9),
            capture_report(2, NOW - timedelta(hours=4), adcs_mode="TARGET", pointing_error_deg=0.2),
            capture_report(3, NOW - timedelta(hours=3), pointing_error_deg=1.5),
            capture_report(4, NOW - timedelta(hours=2), adcs_mode="SUN", pointing_error_deg=0.1),
            capture_report(5, NOW - timedelta(hours=1), on_earth=False),
        ]
    }

    with ops(database_url, yamcs) as client:
        images = images_once(client, 5)

    assert {image["number"]: image["off_target"] for image in images} == {
        1: False,
        2: False,
        3: True,
        4: True,
        5: True,
    }


def test_an_image_whose_footprint_was_in_darkness_is_too_dark(database_url, yamcs):
    # Over Sofia on 31 Oct the Sun is 33° up at 10:00 UTC, 8° at 14:30, and set by 22:00.
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, datetime(2026, 10, 31, 10, tzinfo=UTC)),
            capture_report(2, datetime(2026, 10, 31, 14, 30, tzinfo=UTC)),
            capture_report(3, datetime(2026, 10, 30, 22, tzinfo=UTC)),
            capture_report(4, datetime(2026, 10, 30, 21, tzinfo=UTC), on_earth=False),
        ]
    }

    with ops(database_url, yamcs) as client:
        images = images_once(client, 4)

    # Image 4 saw no ground: off target says so, not too dark.
    assert {image["number"]: image["too_dark"] for image in images} == {
        1: False,
        2: True,
        3: True,
        4: False,
    }


def test_an_image_pointed_off_the_earth_has_no_footprint(database_url, yamcs):
    yamcs.packets = {CAPTURE_REPORT: [capture_report(3, NOW, on_earth=False)]}

    with ops(database_url, yamcs) as client:
        [image] = images_once(client, 1)

    assert [image[key] for key in ("latitude_deg", "longitude_deg", "slant_range_km")] == [
        None,
        None,
        None,
    ]


def test_a_report_that_comes_down_later_still_adds_its_image(database_url, yamcs):
    yamcs.packets = {CAPTURE_REPORT: [capture_report(2, NOW - timedelta(minutes=5))]}

    with ops(database_url, yamcs) as client:
        images_once(client, 1)
        yamcs.packets[CAPTURE_REPORT].insert(0, capture_report(1, NOW - timedelta(hours=2)))
        images = images_once(client, 2)

    assert [image["number"] for image in images] == [2, 1]


def test_with_yamcs_unreadable_the_catalogue_stays_as_it_was(database_url, yamcs):
    yamcs.packets = None

    with ops(database_url, yamcs) as client:
        time.sleep(0.1)
        images = client.get("/images").json()

    assert images == []


def test_a_runs_images_are_its_own(database_url, yamcs, run_yamcs):
    services = FakeScenarioServices()
    yamcs.packets = {CAPTURE_REPORT: [capture_report(1, NOW)]}
    run_yamcs.packets = {CAPTURE_REPORT: [capture_report(1, SCENARIO_NOW, bands="ALL")]}

    with ops(database_url, yamcs, run_yamcs, services) as client:
        mission = str(client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()["id"])
        run = images_once(client, 1, mission)
        live = images_once(client, 1)

    assert [image["file_name"] for image in run] == ["IMG-000001-ALL"]
    assert [image["file_name"] for image in live] == ["IMG-000001-PAN"]


def test_the_payload_store_is_the_newest_live_housekeepings(database_url, yamcs):
    received = NOW - timedelta(seconds=2)
    yamcs.received = {
        "PAYLOAD_USED_MB": ReceivedValue(value=3_225, received_at=received),
        "PAYLOAD_FILL_PCT": ReceivedValue(value=2.52, received_at=received),
        "PAYLOAD_FILES": ReceivedValue(value=40, received_at=received),
    }

    with ops(database_url, yamcs) as client:
        store = client.get("/payload-store").json()
        yamcs.received = {}
        none_yet = client.get("/payload-store").json()

    assert store == {
        "used_mb": 3_225,
        "fill_pct": 2.52,
        "files": 40,
        "received_at": "2026-10-31T14:29:58Z",
        "file_list_at": None,
    }
    assert none_yet == {
        "used_mb": None,
        "fill_pct": None,
        "files": None,
        "received_at": None,
        "file_list_at": None,
    }


GPS_SECONDS_AT_NOW = 1_477_492_218
"""2026-10-31 14:30:00 UTC in GPS seconds."""


def file_list_part(
    made_at: datetime, part: int, parts: int, entries: list[tuple[int, str, datetime]]
) -> tuple[ArchivedPacket, dict[str, object]]:
    """One part of a file list as Yamcs lists and extracts it."""
    values: dict[str, object] = {
        "FILE_LIST_PART": part,
        "FILE_LIST_PARTS": parts,
        "FILE_LIST_COUNT": len(entries),
    }
    if entries:
        values["FILE_LIST_ENTRIES"] = [
            {
                "number": number,
                "bands": bands,
                "size": 25_000_000 if bands == "PAN" else 200_000_000,
                "taken_at": GPS_SECONDS_AT_NOW + int((taken - NOW).total_seconds()),
            }
            for number, bands, taken in entries
        ]
    return ArchivedPacket(generated_at=made_at, sequence_number=2000 + part), values


def test_a_whole_file_list_adds_a_missed_image_and_marks_a_vanished_one_deleted(
    database_url, yamcs
):
    listed_at = NOW - timedelta(minutes=10)
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=3)),
            capture_report(2, NOW - timedelta(hours=2)),
        ],
        FILE_LIST: [
            file_list_part(listed_at, 1, 2, [(2, "PAN", NOW - timedelta(hours=2))]),
            file_list_part(listed_at, 2, 2, [(3, "ALL", NOW - timedelta(hours=1))]),
        ],
    }

    with ops(database_url, yamcs) as client:
        images_once(client, 3)
        # The file list is kept after the Images it adds; read both once it is.
        deadline = time.monotonic() + 3
        while (store := client.get("/payload-store").json())["file_list_at"] is None:
            assert time.monotonic() < deadline, "the file list was never kept"
            time.sleep(0.02)
        images = client.get("/images").json()

    by_number = {image["number"]: image for image in images}
    assert (by_number[1]["state"], by_number[1]["deleted_at"]) == (
        "deleted",
        "2026-10-31T14:20:00Z",
    )
    assert by_number[2]["state"] == "onboard"
    assert by_number[2]["latitude_deg"] == 42.7
    assert (by_number[3]["file_name"], by_number[3]["captured_at"]) == (
        "IMG-000003-ALL",
        "2026-10-31T13:30:00Z",
    )
    assert by_number[3]["latitude_deg"] is None
    # A file list says nothing of how an Image was taken, so it is judged on nothing.
    assert [by_number[3][flag] for flag in ("blurred", "off_target", "too_dark")] == [False] * 3
    assert store["file_list_at"] == "2026-10-31T14:20:00Z"


def test_a_capture_report_after_its_file_list_fills_in_what_the_list_lacked(database_url, yamcs):
    taken_at = NOW - timedelta(hours=2)
    yamcs.packets = {
        FILE_LIST: [file_list_part(NOW - timedelta(minutes=10), 1, 1, [(1, "PAN", taken_at)])]
    }

    with ops(database_url, yamcs) as client:
        [listed] = images_once(client, 1)
        yamcs.packets[CAPTURE_REPORT] = [capture_report(1, taken_at, pointing_error_deg=2.0)]
        time.sleep(0.3)
        [reported] = client.get("/images").json()

    assert (listed["latitude_deg"], listed["adcs_mode"]) == (None, None)
    assert (reported["latitude_deg"], reported["longitude_deg"]) == (42.7, 23.32)
    assert (reported["slant_range_km"], reported["heading_deg"]) == (512.5, 192.25)
    assert (reported["adcs_mode"], reported["off_target"]) == ("NADIR", True)
    assert reported["state"] == "onboard"


def test_a_file_list_missing_a_part_changes_nothing(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [capture_report(1, NOW - timedelta(hours=3))],
        FILE_LIST: [file_list_part(NOW - timedelta(minutes=10), 2, 2, [])],
    }

    with ops(database_url, yamcs) as client:
        [image] = images_once(client, 1)
        time.sleep(0.1)
        store = client.get("/payload-store").json()

    assert image["state"] == "onboard"
    assert store["file_list_at"] is None


def test_an_empty_payload_store_marks_every_earlier_image_deleted(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [capture_report(1, NOW - timedelta(hours=3))],
        FILE_LIST: [file_list_part(NOW - timedelta(minutes=10), 1, 1, [])],
    }

    with ops(database_url, yamcs) as client:
        images_once(client, 1)
        time.sleep(0.2)
        [image] = client.get("/images").json()

    assert image["state"] == "deleted"


def test_a_completed_payload_delete_marks_its_image_deleted(database_url, yamcs):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=3)),
            capture_report(2, NOW - timedelta(hours=2)),
        ]
    }
    yamcs.commands = [
        command("PAYLOAD_DELETE", ["1"], NOW - timedelta(minutes=5), "COMPLETED"),
        command("PAYLOAD_DELETE", ["2"], NOW - timedelta(minutes=4), "FAILED"),
    ]

    with ops(database_url, yamcs) as client:
        images_once(client, 2)
        time.sleep(0.2)
        images = client.get("/images").json()

    assert [(image["number"], image["state"]) for image in images] == [
        (2, "onboard"),
        (1, "deleted"),
    ]


def command(name: str, arguments: list[str], at: datetime, outcome) -> CommandRecord:
    return CommandRecord(
        id=f"{name}-{at.isoformat()}",
        name=name,
        arguments=arguments,
        sent_at=at,
        outcome=outcome,
        message=None,
        waiting_in_queue=False,
    )


def transfer(
    number: int, state: TransferState, at: datetime, *, received: int = 25_000_000
) -> FileTransfer:
    return FileTransfer(
        id=str(number),
        state=state,
        bucket="payload",
        object_name=f"IMG-{number:06d}-PAN",
        total_size=25_000_000,
        size_transferred=received,
        created_at=at,
        transaction=number,
    )


def test_a_completed_file_downlink_marks_its_image_downlinked_with_its_bucket_object(
    database_url, yamcs
):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=3)),
            capture_report(2, NOW - timedelta(hours=2)),
        ]
    }
    yamcs.transfers = [
        transfer(1, "COMPLETED", NOW - timedelta(minutes=10)),
        transfer(2, "RUNNING", NOW - timedelta(minutes=5), received=10_000_000),
    ]

    with ops(database_url, yamcs) as client:
        images_once(client, 2)
        time.sleep(0.2)
        images = {image["number"]: image for image in client.get("/images").json()}
        downlinks = client.get("/file-downlinks").json()

    assert (images[1]["state"], images[1]["bucket_object"]) == (
        "downlinked",
        "payload/IMG-000001-PAN",
    )
    assert images[1]["downlinked_at"] == "2026-10-31T14:30:00Z"
    assert images[2]["state"] == "onboard"
    assert [(each["number"], each["state"], each["bytes_received"]) for each in downlinks] == [
        (2, "sending", 10_000_000),
        (1, "completed", 25_000_000),
    ]


def test_file_downlinks_answer_503_while_yamcs_cant_be_read(database_url, yamcs):
    yamcs.transfers = None

    with ops(database_url, yamcs) as client:
        answer = client.get("/file-downlinks")

    assert answer.status_code == 503


def in_contact(station_id: str, *, sband: bool) -> InContact:
    return InContact(
        station_id=station_id,
        station_name=station_id.title(),
        aos=NOW - timedelta(minutes=2),
        frames_received=0,
        sband=SbandInContact(link_margin_db=12.0, frames_received=900, frames_lost=3)
        if sband
        else None,
    )


@pytest.mark.parametrize(
    ("station_id", "sband", "resumed"), [("svalbard", True, ["2"]), ("dubbo", False, [])]
)
def test_a_paused_file_downlink_is_resumed_only_while_an_s_band_station_is_in_contact(
    database_url, yamcs, station_id, sband, resumed
):
    stations = FakeStations()
    stations.contact = [in_contact(station_id, sband=sband)]
    yamcs.transfers = [
        transfer(1, "COMPLETED", NOW - timedelta(hours=2)),
        transfer(2, "PAUSED", NOW - timedelta(minutes=30), received=10_000_000),
    ]

    with ops(database_url, yamcs, stations=stations):
        time.sleep(0.2)

    assert sorted(set(yamcs.resumed)) == resumed


def test_a_runs_file_downlinks_are_those_numbered_in_its_own_block(database_url, yamcs, run_yamcs):
    services = FakeScenarioServices()

    with ops(database_url, yamcs, run_yamcs, services) as client:
        run = client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()
        first = services.loaded[-1]["first_transaction"]
        run_yamcs.transfers = [
            transfer(1, "COMPLETED", SCENARIO_NOW).model_copy(update={"transaction": 1}),
            transfer(2, "RUNNING", SCENARIO_NOW).model_copy(update={"transaction": first}),
        ]
        downlinks = client.get("/file-downlinks", params={"mission": run["id"]}).json()

    assert first == run["id"] * 100_000
    assert [each["number"] for each in downlinks] == [2]


def test_an_fs_downlink_taken_onboard_shows_as_queued_until_its_transfer_starts(
    database_url, yamcs
):
    yamcs.packets = {
        CAPTURE_REPORT: [
            capture_report(1, NOW - timedelta(hours=3)),
            capture_report(2, NOW - timedelta(hours=2)),
        ]
    }
    yamcs.commands = [
        command("FS_DOWNLINK", ["1"], NOW - timedelta(minutes=6), "COMPLETED"),
        command("FS_DOWNLINK", ["2"], NOW - timedelta(minutes=5), "COMPLETED"),
    ]
    yamcs.transfers = [transfer(1, "RUNNING", NOW - timedelta(minutes=4), received=1_000_000)]

    with ops(database_url, yamcs) as client:
        images_once(client, 2)
        downlinks = client.get("/file-downlinks").json()

    assert [(each["number"], each["state"]) for each in downlinks] == [
        (2, "queued"),
        (1, "sending"),
    ]
    assert downlinks[0]["bytes_total"] == 25_000_000
