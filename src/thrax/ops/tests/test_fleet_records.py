"""Records of several spacecraft: kept apart, read together for a shift, kept after retirement."""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from thrax.fleet.registry import BALKAN_1, BALKAN_2, Fleet, FleetSpacecraft, first_fleet
from thrax.ops.app import create_app
from thrax.ops.choice_entries import (
    ConflictingPass,
    MadeChoice,
    PlannedChoice,
    PredictedConflict,
    TakenChoices,
)
from thrax.ops.flight_dynamics_client import PredictedPass
from thrax.ops.imaging_plans import image_bytes
from thrax.ops.missions import SpacecraftServices
from thrax.ops.sentinel_view import ImageFootprint
from thrax.ops.spacecraft_instances import InstanceUnavailable
from thrax.ops.stations_client import FinishedPass, InContact
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeStations, FakeYamcs
from thrax.ops.yamcs_client import CommandRecord, Outcome

NOW = datetime(2026, 12, 19, 12, tzinfo=UTC)
BALKAN_1_LIVE = f"live-{BALKAN_1}"


class FakeFleet:
    def __init__(self) -> None:
        self.spacecraft: Fleet | None = first_fleet(NOW)

    def read(self) -> Fleet | None:
        return self.spacecraft

    def retire_balkan_1(self) -> None:
        balkan_2, balkan_1 = first_fleet(NOW)
        self.spacecraft = [balkan_2, balkan_1.model_copy(update={"retired_at": NOW})]


class FakeInstances:
    def __init__(self) -> None:
        self.running: set[str] = set()
        self.down = False

    def keep_running(self, spacecraft: FleetSpacecraft) -> bool:
        if self.down:
            raise InstanceUnavailable("Yamcs can't be read")
        was_running = spacecraft.yamcs_instance in self.running
        self.running.add(spacecraft.yamcs_instance)
        return was_running

    def keep_stopped(self, spacecraft: FleetSpacecraft) -> None:
        self.running.discard(spacecraft.yamcs_instance)


class FakeChoices:
    def __init__(self) -> None:
        self.made: list[MadeChoice] | None = []
        self.predicted: list[PredictedConflict] | None = []
        self.planned: dict[str, int] = {}
        self.reachable = True

    def newest_choices(self) -> list[MadeChoice] | None:
        return self.made

    def conflicts(self) -> list[PredictedConflict] | None:
        return self.predicted

    def take_plan(self, choices: list[PlannedChoice]) -> TakenChoices | None:
        if not self.reachable:
            return None
        self.planned = {each.conflict_id: each.spacecraft for each in choices}
        self.predicted = [
            each.model_copy(
                update={
                    "gets_the_station": self.planned[each.id],
                    "chosen_at": NOW,
                    "from_plan": True,
                }
            )
            if each.id in self.planned
            else each
            for each in self.predicted or []
        ]
        return TakenChoices(applied=len(choices), left=0)


class Ops:
    """The ops service over two spacecraft, each with fakes of its own."""

    def __init__(self, database_url: str, now: Callable[[], datetime] = lambda: NOW) -> None:
        self.fleet, self.instances = FakeFleet(), FakeInstances()
        self.choices = FakeChoices()
        self.balkan_1_yamcs = FakeYamcs()
        self.balkan_1_flight_dynamics = FakeFlightDynamics()
        self.balkan_1 = SpacecraftServices(
            FakeStations(), self.balkan_1_flight_dynamics, self.balkan_1_yamcs
        )
        self.balkan_1_stations = FakeStations()
        self.balkan_2_stations, self.balkan_2_yamcs = FakeStations(), FakeYamcs()
        self.app = create_app(
            database_url=database_url,
            stations=self.balkan_2_stations,
            flight_dynamics=FakeFlightDynamics(),
            yamcs=self.balkan_2_yamcs,
            now=now,
            fleet=self.fleet,
            instances=self.instances,
            services_of=lambda _spacecraft: SpacecraftServices(
                self.balkan_1_stations, self.balkan_1.flight_dynamics, self.balkan_1.yamcs
            ),
            fleet_every_s=0.02,
            station_choices=self.choices,
        )


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "It never happened"
        time.sleep(0.02)


def _texts(client: TestClient, mission: str) -> list[tuple[str, str]]:
    entries = client.get("/logbook", params={"limit": 20, "mission": mission}).json()
    return [(entry["mission"], entry["text"]) for entry in entries]


def test_each_spacecraft_has_its_logbook_and_the_shift_reads_them_as_one(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        client.post("/logbook/notes", json={"text": "two"})
        client.post("/logbook/notes", params={"mission": BALKAN_1_LIVE}, json={"text": "one"})

        assert _texts(client, "live") == [("live", "two")]
        assert _texts(client, BALKAN_1_LIVE) == [(BALKAN_1_LIVE, "one")]
        assert _texts(client, "fleet") == [(BALKAN_1_LIVE, "one"), ("live", "two")]


def test_an_anomaly_names_its_spacecraft_and_is_read_only_as_its_own(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        opened = client.post(
            "/anomalies", params={"mission": BALKAN_1_LIVE}, json={"title": "Warm battery"}
        ).json()
        path = f"/anomalies/{opened['number']}"

        assert opened["mission"] == BALKAN_1_LIVE
        assert client.get(path).status_code == 404
        assert client.get(path, params={"mission": BALKAN_1_LIVE}).status_code == 200
        [listed] = client.get("/anomalies", params={"mission": "fleet"}).json()
        assert listed["mission"] == BALKAN_1_LIVE


def test_a_procedure_runs_on_each_spacecraft_at_once(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        procedure = client.get("/procedures").json()[0]["id"]
        path = f"/procedures/{procedure}/runs"

        assert client.post(path).status_code == 201
        assert client.post(path, params={"mission": BALKAN_1_LIVE}).status_code == 201
        assert client.post(path).status_code == 409


def test_an_added_spacecraft_gets_its_instance_and_its_passes_logged(database_url: str) -> None:
    ops = Ops(database_url)
    ops.balkan_1_stations.contact = [
        InContact(
            station_id="svalbard",
            station_name="Svalbard",
            aos=NOW - timedelta(minutes=1),
            frames_received=0,
        )
    ]

    with TestClient(ops.app) as client:
        _until(lambda: len(_texts(client, BALKAN_1_LIVE)) == 1)

        assert ops.instances.running == {"thrax-62611"}
        assert _texts(client, "live") == []
        assert client.get("/fleet-status").json() == [
            {"norad_id": BALKAN_1, "ready": True, "problem": None}
        ]


def test_an_instance_yamcs_cannot_make_now_is_made_once_it_can(database_url: str) -> None:
    ops = Ops(database_url)
    ops.instances.down = True

    with TestClient(ops.app) as client:
        _until(lambda: client.get("/fleet-status").json() != [])
        assert client.get("/fleet-status").json()[0]["problem"] == "Yamcs can't be read"
        ops.instances.down = False
        _until(lambda: client.get("/fleet-status").json()[0]["ready"])


def test_a_retired_spacecraft_keeps_its_records_but_takes_no_more(database_url: str) -> None:
    ops = Ops(database_url)

    def add_note(client: TestClient) -> int:
        return client.post(
            "/logbook/notes", params={"mission": BALKAN_1_LIVE}, json={"text": "last light"}
        ).status_code

    with TestClient(ops.app) as client:
        assert add_note(client) == 201
        _until(lambda: ops.instances.running != set())
        ops.fleet.retire_balkan_1()
        _until(lambda: ops.instances.running == set())

        assert add_note(client) == 409
        assert _texts(client, "fleet") == [(BALKAN_1_LIVE, "last light")]


def test_a_station_choice_is_logged_once_for_the_one_that_got_it(database_url: str) -> None:
    ops = Ops(database_url)
    ops.choices.made = [
        MadeChoice(
            station_id="svalbard",
            between=(BALKAN_2, BALKAN_1),
            overlap_start=NOW + timedelta(hours=1),
            chosen=BALKAN_1,
            chosen_at=NOW,
        )
    ]

    with TestClient(ops.app) as client:
        _until(lambda: _texts(client, "fleet") != [])
        time.sleep(0.1)

        assert _texts(client, "fleet") == [
            (
                BALKAN_1_LIVE,
                "SVALBARD given to BALKAN-1-SIM, not BALKAN-2-SIM, from 13:00:00 UTC",
            )
        ]


def test_a_mission_nobody_flies_is_refused(database_url: str) -> None:
    with TestClient(Ops(database_url).app) as client:
        assert client.get("/anomalies", params={"mission": "live-12345"}).status_code == 404
        assert client.get("/anomalies", params={"mission": "everything"}).status_code == 422


def test_no_capture_is_planned_for_a_spacecraft_without_an_imager(database_url: str) -> None:
    ops = Ops(database_url)
    ops.fleet.spacecraft = [
        each.model_copy(update={"has_imager": each.norad_id != BALKAN_1})
        for each in first_fleet(NOW)
    ]

    with TestClient(ops.app) as client:
        refused = client.post(
            "/imaging-plans/draft/captures",
            params={"mission": BALKAN_1_LIVE},
            json={"opportunity_id": "any", "bands": "PAN"},
        )

    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        "This spacecraft carries no imager.",
    )


def test_the_16u_takes_larger_images_of_less_ground() -> None:
    """An independent hand calculation for the 16U at 500 km.

    Its pixel sees 3.2 um / 1067 mm = 2.999 urad, 1.50 m; 9333 of them are 14.0 km across.
    """
    assert (image_bytes("PAN", "6U"), image_bytes("PAN", "16U")) == (25_000_000, 30_000_000)
    assert image_bytes("ALL", "16U") == 240_000_000
    assert round(ImageFootprint(42.7, 23.3, 500, 0, model="16U").side_m) == 13_995
    assert round(ImageFootprint(42.7, 23.3, 500, 0).side_m) == 19_421


def test_turning_the_automatic_passes_switch_is_logged_once_for_its_spacecraft(
    database_url: str,
) -> None:
    ops = Ops(database_url)
    balkan_2, balkan_1 = first_fleet(NOW)
    ops.fleet.spacecraft = [
        balkan_2,
        balkan_1.model_copy(update={"automatic_passes": False, "automatic_passes_turned_at": NOW}),
    ]

    with TestClient(ops.app) as client:
        _until(lambda: _texts(client, "fleet") != [])
        time.sleep(0.1)

        assert _texts(client, "fleet") == [(BALKAN_1_LIVE, "Automatic Passes off")]


class MovingClock:
    def __init__(self) -> None:
        self.at = NOW

    def __call__(self) -> datetime:
        return self.at


def test_an_added_spacecraft_gets_its_automatic_pass_and_balkan_2_sim_is_left_alone(
    database_url: str,
) -> None:
    clock = MovingClock()
    ops = Ops(database_url, now=clock)
    uplink = InContact(
        station_id="svalbard",
        station_name="Svalbard",
        aos=NOW - timedelta(minutes=1),
        frames_received=40,
        carries_commands=True,
    )
    ops.balkan_1_stations.contact = [uplink]
    ops.balkan_2_stations.contact = [uplink]

    with TestClient(ops.app):
        _until(lambda: ops.instances.running != set())
        time.sleep(0.2)
        clock.at += timedelta(seconds=61)
        _until(lambda: ops.balkan_1_yamcs.sent != [])
        time.sleep(0.2)

    assert ops.balkan_1_yamcs.sent == [("PING", {})]
    assert ops.balkan_2_yamcs.sent == []


def _automatic(name: str, at: datetime, outcome: Outcome | None) -> CommandRecord:
    return CommandRecord(
        id=f"{at:%H%M%S}-automatic-pass-1",
        name=name,
        arguments=[],
        sent_at=at,
        outcome=outcome,
        message=None,
        waiting_in_queue=False,
        origin="automatic-pass",
        station="Svalbard",
    )


def test_s17_reads_each_spacecrafts_last_automatic_pass(database_url: str) -> None:
    ops = Ops(database_url)
    ops.balkan_1_yamcs.commands = [
        _automatic("PING", NOW - timedelta(hours=2), "TIMED OUT"),
        _automatic("PING", NOW - timedelta(minutes=8), "COMPLETED"),
        _automatic("DUMP", NOW - timedelta(minutes=7), None),
    ]

    with TestClient(ops.app) as client:
        _until(lambda: ops.instances.running != set())
        answer = client.get("/automatic-passes").json()

    assert answer == [
        {"mission": "live", "known": True, "last": None},
        {
            "mission": BALKAN_1_LIVE,
            "known": True,
            "last": {
                "at": "2026-12-19T11:52:00Z",
                "station": "Svalbard",
                "ping": "COMPLETED",
                "dump": {"outcome": None},
            },
        },
    ]


def test_s8_and_s17_read_when_each_spacecrafts_watchdog_runs_out(database_url: str) -> None:
    ops = Ops(database_url)
    ops.fleet.spacecraft = first_fleet(NOW - timedelta(days=3))
    ping = _automatic("PING", NOW - timedelta(hours=2), "COMPLETED")
    ops.balkan_1_yamcs.commands = [ping.model_copy(update={"accepted": True})]
    ops.balkan_2_yamcs.commands = None

    with TestClient(ops.app) as client:
        _until(lambda: ops.instances.running != set())
        answer = client.get("/watchdogs").json()

    assert answer == [
        {"mission": "live", "known": False, "runs_out_at": None},
        {"mission": BALKAN_1_LIVE, "known": True, "runs_out_at": "2026-12-21T10:00:00Z"},
    ]


def test_setting_a_priority_is_logged_once_for_its_spacecraft(database_url: str) -> None:
    ops = Ops(database_url)
    balkan_2, balkan_1 = first_fleet(NOW)
    high = balkan_1.model_copy(update={"priority": "HIGH", "priority_set_at": NOW})
    ops.fleet.spacecraft = [balkan_2, high]

    with TestClient(ops.app) as client:
        _until(lambda: _texts(client, "fleet") != [])
        time.sleep(0.1)

        assert _texts(client, "fleet") == [(BALKAN_1_LIVE, "Priority High")]


def _conflict_at_svalbard(chosen_at: datetime | None = None) -> PredictedConflict:
    def side(spacecraft: int, aos: int, los: int) -> ConflictingPass:
        return ConflictingPass(
            spacecraft=spacecraft,
            pass_id=f"svalbard-{aos}",
            aos=NOW + timedelta(minutes=aos),
            los=NOW + timedelta(minutes=los),
            max_elevation_deg=45,
        )

    return PredictedConflict(
        id="one",
        station_id="svalbard",
        overlap_start=NOW + timedelta(minutes=64),
        overlap_end=NOW + timedelta(minutes=70),
        passes=(side(BALKAN_2, 60, 70), side(BALKAN_1, 64, 74)),
        gets_the_station=BALKAN_2,
        chosen_at=chosen_at,
        settled=False,
    )


def test_the_pass_plan_weighs_the_conflicts_by_what_waits(database_url: str) -> None:
    ops = Ops(database_url)
    ops.choices.predicted = [_conflict_at_svalbard()]
    ops.balkan_1_yamcs.held = {"waiting"}
    # Both were heard an hour ago, so only what waits tells them apart.
    for stations in (ops.balkan_1_stations, ops.balkan_2_stations):
        stations.passes = [
            FinishedPass(
                station_id="plana",
                station_name="Plana",
                aos=NOW - timedelta(minutes=70),
                los=NOW - timedelta(minutes=60),
                frames_received=600,
                frames_lost=0,
                best_link_margin_db=9,
                cut=False,
            )
        ]

    with TestClient(ops.app) as client:
        plan = client.get("/pass-plan").json()

    [conflict] = plan["conflicts"]
    assert [each["points"]["waiting"] for each in conflict["passes"]] == [0, 15]
    assert (conflict["gets_the_station"], conflict["decided_by"]) == (BALKAN_1, "points")
    assert [each["waiting_known"] for each in plan["spacecraft"]] == [True, True]


def test_the_pass_plan_keeps_a_choice_made_by_hand_and_says_what_it_cant_read(
    database_url: str,
) -> None:
    ops = Ops(database_url)
    ops.choices.predicted = [_conflict_at_svalbard(chosen_at=NOW)]
    ops.balkan_1_yamcs.held = None

    with TestClient(ops.app) as client:
        plan = client.get("/pass-plan").json()
        ops.choices.predicted = None
        unread = client.get("/pass-plan")

    assert plan["conflicts"][0]["decided_by"] == "hand"
    assert [each["waiting_known"] for each in plan["spacecraft"]] == [True, False]
    assert unread.status_code == 503


def test_there_is_no_pass_plan_until_every_spacecrafts_passes_are_predicted(
    database_url: str,
) -> None:
    ops = Ops(database_url)
    ops.balkan_1_flight_dynamics.predicted = None

    with TestClient(ops.app) as client:
        assert client.get("/pass-plan").json() == {
            "kind": "computing",
            "waiting_for": [BALKAN_1],
        }


def test_the_pass_plan_has_the_conflicts_of_passes_predicted_while_it_was_read(
    database_url: str,
) -> None:
    ops = Ops(database_url)

    class JustPredicted(FakeFlightDynamics):
        def passes(self) -> list[PredictedPass] | None:
            ops.choices.predicted = [_conflict_at_svalbard()]
            return super().passes()

    ops.balkan_1 = SpacecraftServices(ops.balkan_1.stations, JustPredicted(), ops.balkan_1_yamcs)

    with TestClient(ops.app) as client:
        assert len(client.get("/pass-plan").json()["conflicts"]) == 1


def _seen(spacecraft: int, overlap_start: datetime = NOW + timedelta(minutes=64)) -> dict:
    return {
        "decisions": [
            {
                "conflict_id": "one",
                "overlap_start": overlap_start.isoformat(),
                "spacecraft": spacecraft,
            }
        ]
    }


def _change(client: TestClient, spacecraft: int | None) -> int:
    change = {"conflict_id": "one", "spacecraft": spacecraft}
    return client.put("/pass-plan/change", json=change).status_code


def _decision(client: TestClient) -> tuple[int, str]:
    [conflict] = client.get("/pass-plan").json()["conflicts"]
    return conflict["gets_the_station"], conflict["decided_by"]


def test_a_change_to_the_proposal_is_kept_until_it_goes_back_to_the_points(
    database_url: str,
) -> None:
    ops = Ops(database_url)
    ops.choices.predicted = [_conflict_at_svalbard()]

    with TestClient(ops.app) as client:
        by_points = _decision(client)
        assert _change(client, BALKAN_1) == 204
        assert _decision(client) == (BALKAN_1, "hand")
        # A new element set moves the overlap by seconds, and its id with it.
        moved = _conflict_at_svalbard()
        ops.choices.predicted = [
            moved.model_copy(
                update={"id": "moved", "overlap_start": moved.overlap_start + timedelta(seconds=9)}
            )
        ]
        assert _decision(client) == (BALKAN_1, "hand")
        ops.choices.predicted = [_conflict_at_svalbard()]
        assert _change(client, None) == 204
        assert _decision(client) == by_points == (BALKAN_2, "points")
        assert _change(client, 1) == 422
        assert ops.choices.planned == {}


def test_the_later_of_a_choice_on_s4_and_a_change_to_the_proposal_stands(
    database_url: str,
) -> None:
    ops = Ops(database_url)
    ops.choices.predicted = [_conflict_at_svalbard()]

    with TestClient(ops.app) as client:
        _change(client, BALKAN_1)
        ops.choices.predicted = [_conflict_at_svalbard(chosen_at=NOW + timedelta(seconds=1))]
        assert _decision(client) == (BALKAN_2, "hand")
        ops.choices.predicted = [_conflict_at_svalbard(chosen_at=NOW - timedelta(seconds=1))]
        assert _decision(client) == (BALKAN_1, "hand")


def test_approving_has_the_stations_follow_the_plan_with_one_logbook_entry(
    database_url: str,
) -> None:
    ops = Ops(database_url)
    ops.choices.predicted = [_conflict_at_svalbard()]

    with TestClient(ops.app) as client:
        assert client.get("/pass-plan").json()["approved"] is None
        _change(client, BALKAN_1)
        answer = client.post("/pass-plan/approve", json=_seen(BALKAN_1))

        assert answer.json() == {"approved": 1, "begun": 0}
        assert ops.choices.planned == {"one": BALKAN_1}
        approved = client.get("/pass-plan").json()["approved"]
        assert approved == {
            "approved_at": "2026-12-19T12:00:00Z",
            "until": "2026-12-20T12:00:00Z",
            "uncovered": 0,
            "by": None,
        }
        assert _texts(client, "fleet") == [
            ("live", "Pass plan approved · 1 conflict, 1 by hand"),
        ]


def test_a_plan_other_than_the_one_seen_is_refused_and_nothing_changes(database_url: str) -> None:
    ops = Ops(database_url)
    ops.choices.predicted = [_conflict_at_svalbard()]

    with TestClient(ops.app) as client:
        changed = client.post("/pass-plan/approve", json=_seen(BALKAN_1))
        ops.choices.reachable = False
        unreachable = client.post("/pass-plan/approve", json=_seen(BALKAN_2))

        assert changed.status_code == 409
        assert "changed while you were looking" in changed.json()["detail"]
        assert unreachable.status_code == 503
        assert client.get("/pass-plan").json()["approved"] is None
        assert _texts(client, "fleet") == []


def test_an_overlap_begun_since_the_plan_was_seen_stays_as_it_was(database_url: str) -> None:
    ops = Ops(database_url)

    with TestClient(ops.app) as client:
        begun = _seen(BALKAN_1, overlap_start=NOW - timedelta(seconds=5))
        assert client.post("/pass-plan/approve", json=begun).json() == {"approved": 0, "begun": 1}


def test_a_choice_on_s4_isnt_sent_again_and_later_conflicts_are_counted_as_not_covered(
    database_url: str,
) -> None:
    ops = Ops(database_url)
    ops.choices.predicted = [_conflict_at_svalbard(chosen_at=NOW)]

    with TestClient(ops.app) as client:
        client.post("/pass-plan/approve", json=_seen(BALKAN_2))
        assert ops.choices.planned == {}
        ops.choices.predicted = [_conflict_at_svalbard()]
        assert client.get("/pass-plan").json()["approved"]["uncovered"] == 1
