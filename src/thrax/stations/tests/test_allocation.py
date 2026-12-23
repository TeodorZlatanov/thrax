"""Sharing a station out: first come keeps it, the Operator's choice wins, one at a time."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from thrax.stations.allocation import SharedStations, StationChoice, StationChoices
from thrax.stations.app import add_conflict_routes
from thrax.stations.conflicts import ConflictingPass, PredictedConflict

NOON = datetime(2026, 12, 19, 12, tzinfo=UTC)
ONE, TWO, THREE = 69024, 62611, 69903


def at(minutes: float) -> datetime:
    return NOON + timedelta(minutes=minutes)


def who_is_served(
    stations: SharedStations, passes: dict[int, tuple[float, float]], *, until: int
) -> list[int | None]:
    """Fly `passes`, AOS and LOS in minutes, and return who Svalbard served each minute."""
    served = []
    for minute in range(until):
        shares = {
            norad_id: stations.for_spacecraft(norad_id).serves(
                "svalbard", at(minute), in_view=aos <= minute < los
            )
            for norad_id, (aos, los) in passes.items()
        }
        # Each asks in turn, so one that takes over is told at its own next look.
        served.append(stations.serving("svalbard", at(minute)))
        assert list(shares.values()).count(True) <= 1
    return served


def choice(chosen: int, start: float = 4, end: float = 8) -> StationChoice:
    return StationChoice(
        station_id="svalbard",
        between=(ONE, TWO),
        overlap_start=at(start),
        overlap_end=at(end),
        chosen=chosen,
        chosen_at=NOON,
    )


def test_the_pass_that_began_first_keeps_the_station_to_its_end(tmp_path: Path) -> None:
    stations = SharedStations(StationChoices(tmp_path), tmp_path)

    served = who_is_served(stations, {ONE: (0, 8), TWO: (4, 12)}, until=13)

    assert served == [ONE] * 8 + [TWO] * 4 + [None]


def test_the_chosen_spacecraft_takes_over_at_the_overlap(tmp_path: Path) -> None:
    choices = StationChoices(tmp_path)
    choices.add(choice(TWO))

    served = who_is_served(SharedStations(choices, tmp_path), {ONE: (0, 10), TWO: (4, 8)}, until=11)

    # The one left out gets the rest of its Pass back.
    assert served == [ONE] * 4 + [TWO] * 4 + [ONE] * 2 + [None]


def test_a_choice_for_another_overlap_changes_nothing(tmp_path: Path) -> None:
    choices = StationChoices(tmp_path)
    choices.add(choice(TWO, start=500, end=505))

    served = who_is_served(SharedStations(choices, tmp_path), {ONE: (0, 8), TWO: (4, 12)}, until=8)

    assert served == [ONE] * 8


def test_with_three_in_view_one_is_served(tmp_path: Path) -> None:
    stations = SharedStations(StationChoices(tmp_path), tmp_path)

    served = who_is_served(stations, {ONE: (0, 4), TWO: (1, 6), THREE: (2, 8)}, until=8)

    assert served == [ONE] * 4 + [TWO] * 2 + [THREE] * 2


def test_a_restart_in_an_overlap_remembers_whose_pass_began_first(tmp_path: Path) -> None:
    choices = StationChoices(tmp_path)
    before = SharedStations(choices, tmp_path)
    before.see("svalbard", TWO, at(0), in_view=True)
    before.see("svalbard", ONE, at(3), in_view=True)

    after = SharedStations(choices, tmp_path)
    after.see("svalbard", ONE, at(4), in_view=True)
    after.see("svalbard", TWO, at(4), in_view=True)

    assert after.serving("svalbard", at(4)) == TWO


def test_a_spacecraft_nothing_is_heard_of_gives_the_station_up(tmp_path: Path) -> None:
    stations = SharedStations(StationChoices(tmp_path), tmp_path)
    stations.see("svalbard", ONE, at(0), in_view=True)
    stations.see("svalbard", TWO, at(1), in_view=True)

    stations.see("svalbard", TWO, at(3), in_view=True)

    assert stations.serving("svalbard", at(3)) == TWO


def test_choices_survive_a_restart_and_the_newest_wins(tmp_path: Path) -> None:
    StationChoices(tmp_path).add(choice(TWO))
    StationChoices(tmp_path).add(choice(ONE))

    kept = StationChoices(tmp_path).settling("svalbard", TWO, ONE, at(5))

    assert kept is not None
    assert kept.chosen == ONE


class Predicted:
    def __init__(self, conflicts: list[PredictedConflict] | None) -> None:
        self.conflicts = conflicts

    def read(self) -> list[PredictedConflict] | None:
        return self.conflicts


def _side(spacecraft: int, aos: float, los: float) -> ConflictingPass:
    return ConflictingPass(
        spacecraft=spacecraft,
        pass_id=f"svalbard-{aos}",
        aos=at(aos),
        los=at(los),
        max_elevation_deg=30,
        next_aos=None,
    )


CONFLICT = PredictedConflict(
    id="one",
    station_id="svalbard",
    overlap_start=at(4),
    overlap_end=at(8),
    passes=(_side(ONE, 0, 8), _side(TWO, 4, 12)),
)


def _client(
    folder: Path, *, now: datetime, conflicts: list[PredictedConflict] | None
) -> TestClient:
    app = FastAPI()
    add_conflict_routes(
        app,
        source=Predicted(conflicts),
        choices=StationChoices(folder),
        name_of={ONE: "ONE-SIM", TWO: "TWO-SIM"}.__getitem__,
        now=lambda: now,
    )
    return TestClient(app)


def test_a_conflict_goes_to_the_first_pass_until_the_operator_chooses(tmp_path: Path) -> None:
    client = _client(tmp_path, now=at(-60), conflicts=[CONFLICT])

    before = client.get("/conflicts").json()[0]
    after = client.post("/conflicts/one/choice", json={"spacecraft": TWO}).json()

    assert (before["gets_the_station"], before["chosen_at"]) == (ONE, None)
    assert after["gets_the_station"] == TWO
    assert client.get("/conflicts").json()[0]["gets_the_station"] == TWO


def test_the_choices_are_listed_newest_first_for_the_logbook(tmp_path: Path) -> None:
    client = _client(tmp_path, now=at(-60), conflicts=[CONFLICT])
    for chosen in (TWO, ONE):
        client.post("/conflicts/one/choice", json={"spacecraft": chosen})

    assert [each["chosen"] for each in client.get("/choices").json()] == [ONE, TWO]


def test_a_choice_after_the_overlap_began_is_refused(tmp_path: Path) -> None:
    refused = _client(tmp_path, now=at(5), conflicts=[CONFLICT]).post(
        "/conflicts/one/choice", json={"spacecraft": TWO}
    )

    assert refused.status_code == 409
    assert refused.json()["detail"].endswith(" stays with ONE-SIM until 12:08 UTC.")


@pytest.mark.parametrize(
    ("conflicts", "conflict_id", "spacecraft", "status"),
    [([CONFLICT], "other", TWO, 404), ([CONFLICT], "one", THREE, 422), (None, "one", TWO, 503)],
)
def test_a_choice_that_makes_no_sense_is_refused(
    tmp_path: Path,
    conflicts: list[PredictedConflict] | None,
    conflict_id: str,
    spacecraft: int,
    status: int,
) -> None:
    client = _client(tmp_path, now=at(0), conflicts=conflicts)

    answer = client.post(f"/conflicts/{conflict_id}/choice", json={"spacecraft": spacecraft})

    assert answer.status_code == status


def test_an_approved_plan_is_followed_and_stays_out_of_the_choices_by_hand(
    tmp_path: Path,
) -> None:
    client = _client(tmp_path, now=at(-60), conflicts=[CONFLICT])

    taken = client.post(
        "/choices/plan",
        json={
            "choices": [
                {"conflict_id": "one", "spacecraft": TWO},
                {"conflict_id": "over", "spacecraft": ONE},
            ]
        },
    ).json()

    assert taken == {"applied": 1, "left": 1}
    [conflict] = client.get("/conflicts").json()
    assert (conflict["gets_the_station"], conflict["from_plan"]) == (TWO, True)
    assert client.get("/choices").json() == []
    kept = StationChoices(tmp_path).settling("svalbard", ONE, TWO, at(5))
    assert kept is not None and kept.chosen == TWO


def test_a_choice_by_hand_after_the_plan_takes_its_place(tmp_path: Path) -> None:
    client = _client(tmp_path, now=at(-60), conflicts=[CONFLICT])
    planned = {"choices": [{"conflict_id": "one", "spacecraft": TWO}]}
    client.post("/choices/plan", json=planned)

    after = client.post("/conflicts/one/choice", json={"spacecraft": ONE}).json()

    assert (after["gets_the_station"], after["from_plan"]) == (ONE, False)


def test_a_plan_leaves_an_overlap_that_has_begun_as_it_is(tmp_path: Path) -> None:
    client = _client(tmp_path, now=at(5), conflicts=[CONFLICT])

    taken = client.post(
        "/choices/plan", json={"choices": [{"conflict_id": "one", "spacecraft": TWO}]}
    ).json()

    assert taken == {"applied": 0, "left": 1}
    assert client.get("/conflicts").json()[0]["gets_the_station"] == ONE


def test_a_choice_keeps_who_made_it(tmp_path: Path) -> None:
    client = _client(tmp_path, now=at(-60), conflicts=[CONFLICT])
    by = {"account": "11111111-1111-4111-8111-111111111111", "role": "operator"}
    client.post(
        "/conflicts/one/choice",
        json={"spacecraft": TWO},
        headers={"X-Thrax-Account": by["account"], "X-Thrax-Role": by["role"]},
    )

    assert client.get("/choices").json()[0]["by"] == by
    assert StationChoices(tmp_path).newest_by_hand(1)[0].by is not None
