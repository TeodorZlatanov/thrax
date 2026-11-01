"""Imaging Plans: a Draft built from Imaging Opportunities, its Commands, and why it can't fly."""

import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.flight_dynamics_client import AreaOfInterest, ImagingOpportunity
from thrax.ops.images import CAPTURE_REPORT
from thrax.ops.tests.fakes import (
    FakeFlightDynamics,
    FakeScenarioServices,
    FakeStations,
    FakeYamcs,
    NoStations,
)
from thrax.ops.tests.test_images import capture_report
from thrax.ops.yamcs_client import ReceivedValue

NOW = datetime(2026, 10, 31, 8, 0, tzinfo=UTC)
SOFIA = AreaOfInterest(id="sofia", name="Sofia", latitude_deg=42.6977, longitude_deg=23.3219)
CAPE_TOWN = AreaOfInterest(
    id="cape-town", name="Cape Town", latitude_deg=-33.9249, longitude_deg=18.4241
)


def opportunity(area: AreaOfInterest, best: datetime) -> ImagingOpportunity:
    return ImagingOpportunity(
        id=f"{area.id}-{best:%Y%m%dT%H%M%SZ}",
        area_id=area.id,
        start=best - timedelta(seconds=40),
        end=best + timedelta(seconds=40),
        best_at=best,
    )


SOFIA_AT_9 = opportunity(SOFIA, datetime(2026, 10, 31, 9, 14, 2, tzinfo=UTC))
CAPE_TOWN_AT_10 = opportunity(CAPE_TOWN, datetime(2026, 10, 31, 10, 47, 30, tzinfo=UTC))
CAPE_TOWN_SOON_AFTER = opportunity(CAPE_TOWN, datetime(2026, 10, 31, 9, 16, 0, tzinfo=UTC))


@pytest.fixture
def flight_dynamics() -> FakeFlightDynamics:
    fake = FakeFlightDynamics()
    fake.areas = [SOFIA, CAPE_TOWN]
    fake.opportunities = [SOFIA_AT_9, CAPE_TOWN_SOON_AFTER, CAPE_TOWN_AT_10]
    return fake


@pytest.fixture
def yamcs() -> FakeYamcs:
    fake = FakeYamcs(lambda: NOW)
    fake.received = {
        "PAYLOAD_USED_MB": ReceivedValue(value=1000, received_at=NOW),
        "SCHEDULE_COUNT": ReceivedValue(value=2, received_at=NOW),
    }
    return fake


class Clock:
    """The Live Mission's clock, which a test moves on."""

    def __init__(self) -> None:
        self.utc = NOW

    def __call__(self) -> datetime:
        return self.utc


def ops(database_url, yamcs, flight_dynamics, clock=None) -> TestClient:
    return TestClient(
        create_app(
            database_url=database_url,
            stations=NoStations(),
            flight_dynamics=flight_dynamics,
            yamcs=yamcs,
            now=clock or (lambda: NOW),
            images_every_s=0.02,
            scenario_stations=FakeStations(),
            scenario_flight_dynamics=FakeFlightDynamics(),
            scenario_every_s=3600,
        )
    )


def add(client: TestClient, each: ImagingOpportunity, bands: str = "PAN") -> dict:
    response = client.post(
        "/imaging-plans/draft/captures", json={"opportunity_id": each.id, "bands": bands}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_an_empty_draft_starts_on_first_read(database_url, yamcs, flight_dynamics):
    with ops(database_url, yamcs, flight_dynamics) as client:
        plans = client.get("/imaging-plans").json()

    draft = plans["draft"]
    assert (draft["state"], draft["ending_adcs_mode"], draft["captures"]) == ("draft", "NADIR", [])
    assert (draft["commands"], draft["problems"], plans["uplinked"]) == ([], [], [])
    assert draft["free_bytes"] == 128_000_000_000 - 1_000_000_000


def test_two_captures_make_target_and_capture_each_then_the_ending_mode(
    database_url, yamcs, flight_dynamics
):
    with ops(database_url, yamcs, flight_dynamics) as client:
        add(client, CAPE_TOWN_AT_10, "ALL")
        add(client, SOFIA_AT_9)
        client.put("/imaging-plans/draft", json={"ending_adcs_mode": "SUN"})
        draft = client.get("/imaging-plans").json()["draft"]

    assert [
        (each["area_name"], each["bands"], each["size_bytes"]) for each in draft["captures"]
    ] == [
        ("Sofia", "PAN", 25_000_000),
        ("Cape Town", "ALL", 200_000_000),
    ]
    assert draft["captures"][0]["slew_at"] == "2026-10-31T09:09:02Z"
    assert draft["total_bytes"] == 225_000_000
    assert [(each["name"], each["run_at"], each["args"]) for each in draft["commands"]] == [
        (
            "ADCS_TARGET",
            "2026-10-31T09:09:02Z",
            {"latitude": "42.697700", "longitude": "23.321900"},
        ),
        ("IMG_CAPTURE", "2026-10-31T09:14:02Z", {"bands": "PAN"}),
        (
            "ADCS_TARGET",
            "2026-10-31T10:42:30Z",
            {"latitude": "-33.924900", "longitude": "18.424100"},
        ),
        ("IMG_CAPTURE", "2026-10-31T10:47:30Z", {"bands": "ALL"}),
        ("ADCS_MODE", "2026-10-31T10:48:30Z", {"mode": "SUN"}),
    ]
    assert draft["problems"] == []


def test_two_slews_that_overlap_are_refused_naming_both(database_url, yamcs, flight_dynamics):
    with ops(database_url, yamcs, flight_dynamics) as client:
        add(client, SOFIA_AT_9)
        add(client, CAPE_TOWN_SOON_AFTER)
        draft = client.get("/imaging-plans").json()["draft"]

    [problem] = draft["problems"]
    assert problem["text"] == (
        "Sofia at 09:14:02 and Cape Town at 09:16:00 overlap: the second slew starts before the "
        "first scene ends."
    )
    assert problem["capture_ids"] == [each["id"] for each in draft["captures"]]


def test_images_past_the_free_space_are_refused(database_url, yamcs, flight_dynamics):
    yamcs.received["PAYLOAD_USED_MB"] = ReceivedValue(value=127_900, received_at=NOW)

    with ops(database_url, yamcs, flight_dynamics) as client:
        draft = add(client, CAPE_TOWN_AT_10, "ALL")["draft"]

    assert [problem["text"] for problem in draft["problems"]] == [
        "The plan's Images need 200 MB, and the Payload Store has 100 MB free."
    ]


def test_a_plan_needing_more_entries_than_are_free_is_refused(database_url, yamcs, flight_dynamics):
    yamcs.received["SCHEDULE_COUNT"] = ReceivedValue(value=14, received_at=NOW)

    with ops(database_url, yamcs, flight_dynamics) as client:
        draft = add(client, SOFIA_AT_9)["draft"]

    assert [problem["text"] for problem in draft["problems"]] == [
        "The plan needs 3 Onboard Schedule entries, and 2 are free."
    ]


def test_a_capture_whose_window_has_moved_is_refused(database_url, yamcs, flight_dynamics):
    with ops(database_url, yamcs, flight_dynamics) as client:
        add(client, SOFIA_AT_9)
        # A new element set moves the window by more than its half-width.
        flight_dynamics.opportunities = [
            opportunity(SOFIA, SOFIA_AT_9.best_at + timedelta(minutes=2))
        ]
        draft = client.get("/imaging-plans").json()["draft"]

    assert [problem["text"] for problem in draft["problems"]] == [
        "Sofia at 09:14:02 is outside its Imaging Opportunity now. Remove it and add the new one."
    ]


def test_a_first_command_under_2_minutes_away_is_refused(database_url, yamcs, flight_dynamics):
    soon = opportunity(SOFIA, NOW + timedelta(minutes=6))
    flight_dynamics.opportunities = [soon]

    with ops(database_url, yamcs, flight_dynamics) as client:
        draft = add(client, soon)["draft"]

    assert [problem["text"] for problem in draft["problems"]] == [
        "The first Command, at 08:01:00, is less than 2 minutes away. Remove that capture."
    ]


def test_removing_a_capture_takes_it_and_its_commands_out(database_url, yamcs, flight_dynamics):
    with ops(database_url, yamcs, flight_dynamics) as client:
        add(client, SOFIA_AT_9)
        captures = add(client, CAPE_TOWN_SOON_AFTER)["draft"]["captures"]
        response = client.delete(f"/imaging-plans/draft/captures/{captures[1]['id']}")
        missing = client.delete(f"/imaging-plans/draft/captures/{captures[1]['id']}")

    draft = response.json()["draft"]
    assert [each["area_id"] for each in draft["captures"]] == ["sofia"]
    assert len(draft["commands"]) == 3
    assert draft["problems"] == []
    assert missing.status_code == 404


def test_an_opportunity_flight_dynamics_no_longer_has_is_not_added(
    database_url, yamcs, flight_dynamics
):
    with ops(database_url, yamcs, flight_dynamics) as client:
        gone = client.post(
            "/imaging-plans/draft/captures",
            json={"opportunity_id": "sofia-20261030T090000Z", "bands": "PAN"},
        )
        flight_dynamics.opportunities = None
        unreachable = client.post(
            "/imaging-plans/draft/captures", json={"opportunity_id": SOFIA_AT_9.id, "bands": "PAN"}
        )

    assert (gone.status_code, gone.json()["detail"]) == (
        404,
        "That Imaging Opportunity has ended or moved.",
    )
    assert unreachable.status_code == 503


def test_uplinked_the_plan_keeps_its_command_ids_and_a_new_draft_starts(
    database_url, yamcs, flight_dynamics
):
    with ops(database_url, yamcs, flight_dynamics) as client:
        add(client, SOFIA_AT_9)
        refused = client.post("/imaging-plans/draft/uplinked", json={"command_ids": ["a"]})
        plans = client.post(
            "/imaging-plans/draft/uplinked", json={"command_ids": ["c1", "c2", "c3"]}
        ).json()

    assert refused.status_code == 409
    assert plans["draft"]["captures"] == []
    [uplinked] = plans["uplinked"]
    assert (uplinked["state"], uplinked["uplinked_at"]) == ("uplinked", "2026-10-31T08:00:00Z")
    [capture] = uplinked["captures"]
    assert (capture["command_ids"], capture["outcome"]) == (["c1", "c2"], "waiting")


def test_a_runs_draft_is_its_own_and_the_live_one_stays(database_url, yamcs, flight_dynamics):
    with ops(database_url, yamcs, flight_dynamics) as client:
        add(client, SOFIA_AT_9)
        ended = client.post(
            "/imaging-plans/draft/captures",
            params={"mission": "12"},
            json={"opportunity_id": SOFIA_AT_9.id, "bands": "PAN"},
        )
        live = client.get("/imaging-plans").json()

    assert ended.status_code == 409
    assert len(live["draft"]["captures"]) == 1


def outcomes_once(client: TestClient, wanted: list[str]) -> list[tuple[str, int | None]]:
    """The uplinked plan's captures' outcomes, once they are `wanted` or 3 s have passed."""
    deadline = time.monotonic() + 3
    while True:
        [plan] = client.get("/imaging-plans").json()["uplinked"]
        found = [(each["outcome"], each["image_number"]) for each in plan["captures"]]
        if [outcome for outcome, _ in found] == wanted or time.monotonic() > deadline:
            return found
        time.sleep(0.02)


def test_a_capture_turns_captured_by_the_image_its_report_brought(
    database_url, yamcs, flight_dynamics
):
    with ops(database_url, yamcs, flight_dynamics) as client:
        add(client, SOFIA_AT_9)
        add(client, CAPE_TOWN_AT_10)
        client.post("/imaging-plans/draft/uplinked", json={"command_ids": [*"abcde"]})
        # Sofia's report comes down, timed 1 s after the capture by the onboard clock.
        yamcs.packets = {
            CAPTURE_REPORT: [capture_report(7, SOFIA_AT_9.best_at + timedelta(seconds=1))]
        }
        found = outcomes_once(client, ["captured", "waiting"])

    assert found == [("captured", 7), ("waiting", None)]


def test_a_capture_with_no_report_12_hours_on_is_missed(database_url, yamcs, flight_dynamics):
    clock = Clock()

    with ops(database_url, yamcs, flight_dynamics, clock) as client:
        add(client, SOFIA_AT_9)
        client.post("/imaging-plans/draft/uplinked", json={"command_ids": [*"abc"]})
        clock.utc = SOFIA_AT_9.best_at + timedelta(hours=11)
        still = outcomes_once(client, ["missed"])
        clock.utc = SOFIA_AT_9.best_at + timedelta(hours=12, seconds=1)
        found = outcomes_once(client, ["missed"])

    assert still == [("waiting", None)]
    assert found == [("missed", None)]


def test_a_runs_plans_come_from_its_own_opportunities_and_leave_the_live_ones(
    database_url, yamcs, flight_dynamics
):
    run_flight_dynamics = FakeFlightDynamics()
    run_flight_dynamics.areas = [CAPE_TOWN]
    in_the_run = opportunity(CAPE_TOWN, datetime(2026, 10, 30, 1, 20, tzinfo=UTC))
    run_flight_dynamics.opportunities = [in_the_run]
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=flight_dynamics,
        yamcs=yamcs,
        now=lambda: NOW,
        scenario_services=FakeScenarioServices(),
        scenario_yamcs=FakeYamcs(lambda: datetime(2026, 10, 29, 23, 46, tzinfo=UTC)),
        scenario_stations=FakeStations(),
        scenario_flight_dynamics=run_flight_dynamics,
        scenario_every_s=3600,
    )

    with TestClient(app) as client:
        add(client, SOFIA_AT_9)
        mission = str(client.post("/scenario-runs", json={"scenario_id": "quiet-day"}).json()["id"])
        live_only = client.post(
            "/imaging-plans/draft/captures",
            params={"mission": mission},
            json={"opportunity_id": SOFIA_AT_9.id, "bands": "PAN"},
        )
        added = client.post(
            "/imaging-plans/draft/captures",
            params={"mission": mission},
            json={"opportunity_id": in_the_run.id, "bands": "ALL"},
        )
        live = client.get("/imaging-plans").json()["draft"]

    assert live_only.status_code == 404
    run = added.json()["draft"]
    assert [(each["area_id"], each["bands"]) for each in run["captures"]] == [("cape-town", "ALL")]
    assert run["problems"] == []
    assert [each["area_id"] for each in live["captures"]] == ["sofia"]
