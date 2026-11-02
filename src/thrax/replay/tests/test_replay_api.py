"""The replay service's API: fetching, keeping, opening and playing CatSat stretches."""

import json
import threading
import time
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fastapi.testclient import TestClient

from thrax.replay.app import create_app
from thrax.replay.celestrak import CatSatElementSets
from thrax.replay.opening import ReplayArchiveUnavailable
from thrax.replay.playhead import YamcsReplayProcessor
from thrax.replay.satnogs import SatnogsDb
from thrax.replay.tests.recorded_catsat import CATSAT_ELEMENT_SET, CATSAT_FRAMES

NOW = datetime(2026, 11, 1, 18, tzinfo=UTC)


class FakeArchive:
    """Replay's Yamcs instance: records clearing and the Frames sent, or fails as a test sets."""

    def __init__(self, failing: bool = False) -> None:
        self.failing = failing
        self.calls: list[str] = []
        self.sent: list[bytes] = []

    def clear(self) -> None:
        if self.failing:
            raise ReplayArchiveUnavailable("Yamcs can't be reached")
        self.calls.append("clear")

    def send(self, frames, pause) -> None:
        self.calls.append("send")
        self.sent.extend(frame.frame for frame in frames)


class FakeYamcs:
    """Yamcs's processor API on Replay's instance, keeping one replay processor as Yamcs does."""

    def __init__(self) -> None:
        self.processor: dict | None = None
        self.changes: list[dict] = []
        self.reachable = True

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if not self.reachable:
            raise httpx2.ConnectError("Connection refused", request=request)
        if request.method == "POST":
            body = json.loads(request.content)
            config = json.loads(body["config"])
            assert (body["name"], body["type"], body["persistent"]) == (
                "replay",
                "replay-archive",
                True,
            )
            self.processor = {
                "replayState": "INITIALIZATION",
                "time": "1970-01-01T00:00:00Z",
                "replayRequest": config,
            }
            return httpx2.Response(200, json=self.processor)
        if self.processor is None:
            return httpx2.Response(404, json={"msg": "No such processor"})
        if request.method == "DELETE":
            self.processor = None
            return httpx2.Response(200)
        if request.method == "PATCH":
            change = json.loads(request.content)
            self.changes.append(change)
            if "seek" in change:
                self.processor |= {"time": change["seek"], "replayState": "RUNNING"}
            if "state" in change:
                self.processor["replayState"] = change["state"].upper()
            if "speed" in change:
                self.processor["replayRequest"]["speed"]["param"] = float(change["speed"][:-1])
        return httpx2.Response(200, json=self.processor)


NEXT_PAGE = "https://satnogs.test/api/telemetry/?cursor=page2"


def record(beacon_type: int, observer: str = "KB9JHU-EM69uf", observation: int = 15335097) -> dict:
    recorded = CATSAT_FRAMES[beacon_type]
    return {
        "frame": recorded.frame.hex().upper(),
        "timestamp": recorded.received_at.isoformat().replace("+00:00", "Z"),
        "observation_id": observation,
        "observer": observer,
        "norad_cat_id": 60246,
    }


class FakeSatnogs:
    """SatNOGS DB's telemetry API, answering each request from the pages a test sets."""

    def __init__(self, pages: list[httpx2.Response]) -> None:
        self.pages = pages
        self.asked: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(request)
        return self.pages[len(self.asked) - 1]


def page(records: list[dict], next_url: str | None = None) -> httpx2.Response:
    return httpx2.Response(200, json={"next": next_url, "previous": None, "results": records})


def celestrak(answer: httpx2.Response) -> CatSatElementSets:
    return CatSatElementSets(
        "https://celestrak.test/gp.php", transport=httpx2.MockTransport(lambda _: answer)
    )


def replay(
    tmp_path,
    satnogs: FakeSatnogs | None,
    element_set: httpx2.Response | None = None,
    archive: FakeArchive | None = None,
    yamcs: FakeYamcs | None = None,
):
    pauses: list[float] = []
    app = create_app(
        archive=archive or FakeArchive(),
        processor=YamcsReplayProcessor(
            "https://yamcs.test/yamcs",
            "thrax-replay",
            transport=httpx2.MockTransport(yamcs or FakeYamcs()),
        ),
        store_folder=tmp_path,
        telemetry=None
        if satnogs is None
        else SatnogsDb(
            "the-token", "https://satnogs.test", transport=httpx2.MockTransport(satnogs)
        ),
        element_sets=celestrak(element_set or httpx2.Response(200, json=[CATSAT_ELEMENT_SET])),
        now=lambda: NOW,
        pause=pauses.append,
    )
    return TestClient(app), pauses


def fetched(client: TestClient) -> dict:
    """Start a fetch and return its progress once it has ended."""
    assert client.post("/fetch").status_code == 202
    deadline = time.monotonic() + 5
    while (progress := client.get("/fetch").json())["state"] == "fetching":
        assert time.monotonic() < deadline, "the fetch never ended"
        time.sleep(0.02)
    return progress


def test_a_fetch_pages_through_satnogs_10_s_apart_and_keeps_each_frame_once_in_time_order(
    tmp_path,
):
    satnogs = FakeSatnogs(
        [
            page([record(2), record(1)], NEXT_PAGE),
            page([record(1), record(3, observer="OK1AA-JN79ra", observation=15323519)]),
        ]
    )
    client, pauses = replay(tmp_path, satnogs)

    progress = fetched(client)
    [stretch] = client.get("/stretches").json()

    assert (progress["state"], progress["pages"], progress["frames"]) == ("kept", 2, 3)
    assert pauses == [10.0]
    first, second = satnogs.asked
    assert first.headers["Authorization"] == "Token the-token"
    assert dict(first.url.params) == {
        "satellite": "60246",
        "start": "2026-10-18T18:00:00Z",
        "end": "2026-11-01T18:00:00Z",
        "format": "json",
    }
    assert str(second.url) == NEXT_PAGE
    assert (stretch["id"], stretch["frame_count"], stretch["partial_reason"]) == (
        "catsat-20261101T180000Z",
        3,
        None,
    )
    assert stretch["element_set"]["NORAD_CAT_ID"] == 60246
    frames = [json.loads(line) for line in (tmp_path / stretch["id"] / "frames.jsonl").open()]
    received = [frame["received_at"] for frame in frames]
    assert received == sorted(received)


def test_each_station_is_placed_by_its_observers_grid_locator(tmp_path):
    satnogs = FakeSatnogs([page([record(1, observer="W1AW-FN31pr"), record(2, observer="NOGRID")])])
    client, _ = replay(tmp_path, satnogs)

    fetched(client)
    [stretch] = client.get("/stretches").json()

    by_observer = {station["observer"]: station for station in stretch["stations"]}
    assert by_observer["W1AW-FN31pr"]["latitude_deg"] == pytest.approx(41.7292, abs=1e-4)
    assert by_observer["W1AW-FN31pr"]["longitude_deg"] == pytest.approx(-72.7083, abs=1e-4)
    assert by_observer["NOGRID"]["latitude_deg"] is None


def test_with_no_token_no_fetch_starts(tmp_path):
    client, _ = replay(tmp_path, None)

    assert client.get("/status").json() == {"token_set": False}
    answer = client.post("/fetch")

    assert answer.status_code == 409
    assert "THRAX_SATNOGS_TOKEN" in answer.json()["detail"]


def test_a_refusal_on_a_later_page_keeps_what_came_before_as_a_partial_stretch(tmp_path):
    satnogs = FakeSatnogs([page([record(1), record(2)], NEXT_PAGE), httpx2.Response(403)])
    client, _ = replay(tmp_path, satnogs)

    progress = fetched(client)
    [stretch] = client.get("/stretches").json()

    assert (progress["state"], progress["reason"]) == ("stopped", "SatNOGS refused the token")
    assert (stretch["frame_count"], stretch["partial_reason"]) == (2, "SatNOGS refused the token")


def test_a_timeout_on_the_first_page_keeps_nothing_and_says_why(tmp_path):
    def too_slow(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("no answer", request=request)

    app = create_app(
        processor=YamcsReplayProcessor(
            "https://yamcs.test/yamcs", "thrax-replay", transport=httpx2.MockTransport(FakeYamcs())
        ),
        archive=FakeArchive(),
        store_folder=tmp_path,
        telemetry=SatnogsDb("t", "https://satnogs.test", transport=httpx2.MockTransport(too_slow)),
        element_sets=celestrak(httpx2.Response(200, json=[CATSAT_ELEMENT_SET])),
        now=lambda: NOW,
        pause=lambda _: None,
    )
    client = TestClient(app)

    progress = fetched(client)

    assert (progress["state"], progress["reason"]) == ("stopped", "SatNOGS isn't answering")
    assert client.get("/stretches").json() == []


def test_without_an_element_set_from_celestrak_the_stretch_is_kept_without_one(tmp_path):
    client, _ = replay(
        tmp_path, FakeSatnogs([page([record(1)])]), httpx2.Response(200, text="No GP data found")
    )

    fetched(client)
    [stretch] = client.get("/stretches").json()

    assert stretch["element_set"] is None
    assert stretch["frame_count"] == 1


def test_deleting_a_stretch_removes_it_and_its_frames(tmp_path):
    client, _ = replay(tmp_path, FakeSatnogs([page([record(1)])]))
    fetched(client)
    [stretch] = client.get("/stretches").json()

    assert client.delete(f"/stretches/{stretch['id']}").status_code == 204

    assert client.get("/stretches").json() == []
    assert not (tmp_path / stretch["id"]).exists()
    assert client.delete(f"/stretches/{stretch['id']}").status_code == 404


def test_a_second_fetch_while_one_runs_is_refused(tmp_path):
    satnogs = FakeSatnogs([page([record(1)], NEXT_PAGE), page([record(2)])])
    gate: list[float] = []
    released = threading.Event()

    def held(seconds: float) -> None:
        gate.append(seconds)
        released.wait(5)

    app = create_app(
        processor=YamcsReplayProcessor(
            "https://yamcs.test/yamcs", "thrax-replay", transport=httpx2.MockTransport(FakeYamcs())
        ),
        archive=FakeArchive(),
        store_folder=tmp_path,
        telemetry=SatnogsDb("t", "https://satnogs.test", transport=httpx2.MockTransport(satnogs)),
        element_sets=celestrak(httpx2.Response(200, json=[CATSAT_ELEMENT_SET])),
        now=lambda: NOW,
        pause=held,
    )
    client = TestClient(app)

    assert client.post("/fetch").status_code == 202
    deadline = time.monotonic() + 5
    while not gate:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    progress = client.get("/fetch").json()
    second = client.post("/fetch")
    released.set()

    assert second.status_code == 409
    assert progress["next_request_at"] == (NOW + timedelta(seconds=10)).isoformat().replace(
        "+00:00", "Z"
    )


def opened(client: TestClient, stretch_id: str) -> dict:
    """Open a stretch and return the progress once it has ended."""
    assert client.post(f"/stretches/{stretch_id}/open").status_code == 202
    deadline = time.monotonic() + 5
    while (progress := client.get("/open").json())["state"] == "opening":
        assert time.monotonic() < deadline, "the stretch never opened"
        time.sleep(0.02)
    return progress


def test_opening_a_stretch_clears_replays_instance_then_sends_its_frames_in_order(tmp_path):
    archive = FakeArchive()
    client, _ = replay(
        tmp_path, FakeSatnogs([page([record(3), record(1), record(2)])]), archive=archive
    )
    fetched(client)
    [stretch] = client.get("/stretches").json()

    progress = opened(client, stretch["id"])

    assert progress == {
        "state": "open",
        "kind": "catsat",
        "replay_id": stretch["id"],
        "step": "sending",
        "sent": 3,
        "total": 3,
        "reason": None,
    }
    assert archive.calls == ["clear", "send"]
    assert archive.sent == sorted(
        archive.sent,
        key=lambda frame: next(r.received_at for r in CATSAT_FRAMES.values() if r.frame == frame),
    )


def test_a_stretch_that_cant_be_opened_says_why(tmp_path):
    client, _ = replay(
        tmp_path, FakeSatnogs([page([record(1)])]), archive=FakeArchive(failing=True)
    )
    fetched(client)
    [stretch] = client.get("/stretches").json()

    progress = opened(client, stretch["id"])

    assert (progress["state"], progress["reason"]) == ("failed", "Yamcs can't be reached")
    assert client.post("/stretches/catsat-nothing/open").status_code == 404


def test_the_timeline_groups_frames_by_observation_and_counts_what_wont_decode(tmp_path):
    undecoded = record(2) | {"frame": "83E780010111" + record(2)["frame"][12:]}
    short = record(1, observation=15323519) | {"frame": "83E78001"}
    satnogs = FakeSatnogs(
        [page([record(1), record(2), undecoded, short, record(3, observation=15323519)])]
    )
    client, _ = replay(tmp_path, satnogs)
    fetched(client)
    [stretch] = client.get("/stretches").json()

    answer = client.get(f"/stretches/{stretch['id']}/timeline").json()

    assert [(each["observation_id"], each["frames"]) for each in answer["heard"]] == [
        (15323519, 2),
        (15335097, 3),
    ]
    assert (answer["not_decoded"], answer["unreadable"]) == (1, 1)


def test_frames_with_no_observation_are_split_into_passes_by_their_gaps(tmp_path):
    # Observers who submit straight from their station send Frames with no SatNOGS observation.
    first = record(1, observer="KK7IGS-RR-DM42og") | {"observation_id": None}
    same_pass = record(2, observer="KK7IGS-RR-DM42og") | {
        "observation_id": None,
        "timestamp": "2026-11-01T07:15:00Z",
    }
    next_day = record(3, observer="KK7IGS-RR-DM42og") | {
        "observation_id": None,
        "timestamp": "2026-11-02T03:16:00Z",
    }
    client, _ = replay(tmp_path, FakeSatnogs([page([first, same_pass, next_day])]))
    fetched(client)
    [stretch] = client.get("/stretches").json()

    heard = client.get(f"/stretches/{stretch['id']}/timeline").json()["heard"]

    assert [(each["start"][:16], each["end"][:16], each["frames"]) for each in heard] == [
        ("2026-11-01T07:09", "2026-11-01T07:15", 2),
        ("2026-11-02T03:16", "2026-11-02T03:16", 1),
    ]


def opened_stretch(tmp_path, yamcs: FakeYamcs) -> tuple[TestClient, dict]:
    """A client with one fetched stretch, opened."""
    client, _ = replay(tmp_path, FakeSatnogs([page([record(1), record(2)])]), yamcs=yamcs)
    fetched(client)
    [stretch] = client.get("/stretches").json()
    assert opened(client, stretch["id"])["state"] == "open"
    return client, stretch


def test_opening_a_stretch_makes_its_replay_processor_paused_at_its_start(tmp_path):
    yamcs = FakeYamcs()
    client, stretch = opened_stretch(tmp_path, yamcs)

    assert yamcs.processor is not None
    request = yamcs.processor["replayRequest"]
    assert (request["start"], request["stop"], request["autostart"]) == (
        stretch["start"],
        stretch["end"],
        False,
    )
    assert client.get("/playhead").json() == {
        "state": "paused",
        "at": stretch["start"],
        "speed": 1,
    }


def test_play_speed_and_pause_each_reach_yamcs_and_the_playhead_answers_what_it_says(tmp_path):
    yamcs = FakeYamcs()
    client, _ = opened_stretch(tmp_path, yamcs)

    playing = client.patch("/playhead", json={"playing": True, "speed": 60}).json()
    paused = client.patch("/playhead", json={"playing": False}).json()

    assert yamcs.changes == [{"speed": "60x"}, {"state": "running"}, {"state": "paused"}]
    assert (playing["state"], playing["speed"]) == ("playing", 60)
    assert paused["state"] == "paused"


def test_moving_a_paused_playhead_holds_it_where_it_lands(tmp_path):
    yamcs = FakeYamcs()
    client, _ = opened_stretch(tmp_path, yamcs)

    moved = client.patch("/playhead", json={"at": "2026-10-25T12:00:00Z"}).json()

    # Yamcs plays on after a seek, so the service pauses it again.
    assert yamcs.changes == [{"seek": "2026-10-25T12:00:00Z"}, {"state": "paused"}]
    assert (moved["state"], moved["at"]) == ("paused", "2026-10-25T12:00:00Z")


def test_moving_a_playing_playhead_plays_on_from_there(tmp_path):
    yamcs = FakeYamcs()
    client, _ = opened_stretch(tmp_path, yamcs)
    client.patch("/playhead", json={"playing": True})

    moved = client.patch("/playhead", json={"at": "2026-10-25T12:00:00Z"}).json()

    assert yamcs.changes[-1] == {"seek": "2026-10-25T12:00:00Z"}
    assert moved["state"] == "playing"


def test_play_once_the_replay_has_ended_starts_it_again(tmp_path):
    yamcs = FakeYamcs()
    client, stretch = opened_stretch(tmp_path, yamcs)
    assert yamcs.processor is not None
    yamcs.processor |= {"replayState": "STOPPED", "time": "2026-11-01T17:00:00Z"}
    assert client.get("/playhead").json()["state"] == "ended"

    client.patch("/playhead", json={"playing": True})

    assert yamcs.changes == [{"seek": stretch["start"]}]


def test_the_playhead_cant_leave_the_open_stretch(tmp_path):
    yamcs = FakeYamcs()
    client, _ = opened_stretch(tmp_path, yamcs)

    before = client.patch("/playhead", json={"at": "2020-01-01T00:00:00Z"})

    assert before.status_code == 422
    assert client.patch("/playhead", json={"speed": 5}).status_code == 422
    assert yamcs.changes == []


def test_with_nothing_open_there_is_no_playhead_to_move(tmp_path):
    client, _ = replay(tmp_path, None)

    assert client.get("/playhead").json() == {"state": "none", "at": None, "speed": 1}
    assert client.patch("/playhead", json={"playing": True}).status_code == 409


def test_deleting_the_open_stretch_deletes_its_processor(tmp_path):
    yamcs = FakeYamcs()
    client, stretch = opened_stretch(tmp_path, yamcs)

    assert client.delete(f"/stretches/{stretch['id']}").status_code == 204

    assert yamcs.processor is None
    assert client.get("/open").json()["state"] == "none"
    assert client.get("/playhead").json()["state"] == "none"


def test_yamcs_not_answering_is_a_503_the_browser_retries(tmp_path):
    yamcs = FakeYamcs()
    client, _ = opened_stretch(tmp_path, yamcs)
    yamcs.reachable = False

    assert client.get("/playhead").status_code == 503
    assert client.patch("/playhead", json={"playing": True}).status_code == 503


def test_the_frame_at_a_moment_is_the_last_catsat_sent_by_then_first_heard(tmp_path):
    # Type 5 went up at 23:18:05 onboard and came down at 23:18:08; type 3 a minute later.
    late_station = record(5, observer="F5WK-JN18hp") | {"timestamp": "2026-10-30T23:18:20Z"}
    client, _ = replay(
        tmp_path, FakeSatnogs([page([record(3), record(5), late_station, record(1)])])
    )
    fetched(client)
    [stretch] = client.get("/stretches").json()
    url = f"/stretches/{stretch['id']}/frame"

    between = client.get(url, params={"at": "2026-10-30T23:18:30Z"}).json()

    assert between == {
        "onboard_at": "2026-10-30T23:18:05Z",
        "received_at": "2026-10-30T23:18:08Z",
        "observer": "KB9JHU-EM69uf",
        "beacon_type": 5,
    }
    assert client.get(url, params={"at": "2026-10-30T23:19:01Z"}).json()["beacon_type"] == 3
    assert client.get(url, params={"at": "2026-10-30T23:00:00Z"}).json() is None
    assert (
        client.get("/stretches/catsat-nothing/frame", params={"at": NOW.isoformat()}).status_code
        == 404
    )


def test_the_open_stretch_stays_open_when_the_service_restarts(tmp_path):
    yamcs = FakeYamcs()
    _, stretch = opened_stretch(tmp_path, yamcs)

    restarted, _ = replay(tmp_path, None, yamcs=yamcs)

    assert restarted.get("/open").json()["replay_id"] == stretch["id"]
    assert restarted.get("/playhead").json()["state"] == "paused"


def kept_without_an_orbit(
    tmp_path, celestrak_answers: list[httpx2.Response]
) -> tuple[TestClient, dict]:
    """A client whose one stretch was kept when CelesTrak gave no element set."""
    answers = iter(celestrak_answers)
    app = create_app(
        processor=YamcsReplayProcessor(
            "https://yamcs.test/yamcs", "thrax-replay", transport=httpx2.MockTransport(FakeYamcs())
        ),
        archive=FakeArchive(),
        store_folder=tmp_path,
        telemetry=SatnogsDb(
            "the-token",
            "https://satnogs.test",
            transport=httpx2.MockTransport(FakeSatnogs([page([record(1)])])),
        ),
        element_sets=CatSatElementSets(
            "https://celestrak.test/gp.php", transport=httpx2.MockTransport(lambda _: next(answers))
        ),
        now=lambda: NOW,
        pause=lambda _: None,
    )
    client = TestClient(app)
    fetched(client)
    [stretch] = client.get("/stretches").json()
    assert stretch["element_set"] is None
    return client, stretch


def test_asking_celestrak_again_keeps_the_element_set_it_gives(tmp_path):
    client, stretch = kept_without_an_orbit(
        tmp_path,
        [httpx2.Response(503), httpx2.Response(200, json=[CATSAT_ELEMENT_SET])],
    )

    asked = client.post(f"/stretches/{stretch['id']}/element-set")

    assert asked.status_code == 200
    assert asked.json()["element_set"]["EPOCH"] == CATSAT_ELEMENT_SET["EPOCH"]
    assert asked.json()["element_set_asked_at"] == "2026-11-01T18:00:00Z"
    [kept] = client.get("/stretches").json()
    assert kept["element_set"] == CATSAT_ELEMENT_SET
    assert client.post(f"/stretches/{stretch['id']}/element-set").status_code == 409


def test_celestrak_failing_again_keeps_no_element_set_and_says_why(tmp_path):
    client, stretch = kept_without_an_orbit(tmp_path, [httpx2.Response(503), httpx2.Response(503)])

    asked = client.post(f"/stretches/{stretch['id']}/element-set")

    assert asked.status_code == 503
    assert "CelesTrak" in asked.json()["detail"]
    assert client.get("/stretches").json()[0]["element_set"] is None


def test_a_stretch_without_an_element_set_has_no_orbit_to_draw(tmp_path):
    client, stretch = kept_without_an_orbit(tmp_path, [httpx2.Response(503)])

    orbit = client.get(f"/stretches/{stretch['id']}/orbit", params={"at": NOW.isoformat()})

    assert orbit.json() == {"kind": "no_orbit"}


def test_the_orbit_around_the_playhead_comes_from_the_stretchs_element_set(tmp_path):
    client, _ = replay(tmp_path, FakeSatnogs([page([record(1)])]))
    fetched(client)
    [stretch] = client.get("/stretches").json()
    at = "2026-11-01T07:09:30Z"

    orbit = client.get(f"/stretches/{stretch['id']}/orbit", params={"at": at}).json()

    assert orbit["kind"] == "track"
    assert orbit["computed_for_utc"] == at
    assert orbit["element_set_epoch"].startswith("2026-11-01T03:55:15")
    # One orbit either side, at 30 s: CatSat goes round in about 90 minutes.
    assert 340 < len(orbit["ground_track"]) < 380
    assert orbit["ground_track"][len(orbit["ground_track"]) // 2]["utc"] == at
    middle = orbit["ground_track"][len(orbit["ground_track"]) // 2]
    assert orbit["position"]["latitude_deg"] == pytest.approx(middle["latitude_deg"])
    assert 300 < orbit["position"]["altitude_km"] < 400
    # Two orbits of a low orbit pass through the Earth's shadow at least once.
    assert len(orbit["eclipses"]) >= 1
    assert -23.5 <= orbit["subsolar_latitude_deg"] <= -14
