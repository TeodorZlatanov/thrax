"""What the Operator does in Yamcs through ops: Commands, the next-pass queue and alarms."""

import json
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient

from thrax.made_by import MadeBy
from thrax.ops.app import create_app
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeYamcs, NoStations
from thrax.ops.yamcs_client import (
    ActiveAlarm,
    YamcsClient,
    YamcsRefused,
    YamcsUnreachable,
    queued_by,
)

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
IVO = MadeBy.model_validate({"account": "7f0c2f8e-3a55-4b3e-9d1a-0d2c5c3a9b11", "role": "operator"})
BATTERY = {"processor": "realtime", "name": "/BALKAN2/BAT_SOC", "seq_num": 4}


@pytest.fixture
def yamcs() -> FakeYamcs:
    return FakeYamcs(lambda: NOW)


@pytest.fixture
def client(database_url, yamcs):
    app = create_app(
        database_url=database_url,
        stations=NoStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=yamcs,
        now=lambda: NOW,
    )
    with TestClient(app) as opened:
        yield opened


def test_a_command_waits_in_the_queue_until_it_is_released(client, yamcs):
    queued = client.post("/commands", json={"name": "SET_MODE", "arguments": {"mode": "NOMINAL"}})
    command_id = queued.json()["id"]

    assert queued.status_code == 201
    assert yamcs.issued == [("SET_MODE", {"mode": "NOMINAL"}, None)]
    assert yamcs.held == {command_id}
    assert client.post(f"/commands/{command_id}/release").status_code == 204
    assert yamcs.released == [command_id]
    again = client.post(f"/commands/{command_id}/release")
    assert again.status_code == 409
    assert again.json()["detail"] == "That Command isn't in the next-pass queue any more."


def test_a_command_for_the_onboard_schedule_says_when_it_runs(client, yamcs):
    client.post("/commands", json={"name": "PING", "run_at": "2026-12-23T18:00:00+00:00"})

    assert yamcs.issued == [("PING", {}, datetime(2026, 12, 23, 18, tzinfo=UTC))]


def test_a_command_removed_from_the_queue_never_goes_up(client, yamcs):
    command_id = client.post("/commands", json={"name": "PING"}).json()["id"]

    assert client.delete(f"/commands/{command_id}").status_code == 204
    assert (yamcs.held, yamcs.released, yamcs.rejected) == (set(), [], [command_id])


def test_what_isnt_a_command_or_a_mission_is_refused_before_yamcs(client, yamcs):
    assert client.post("/commands", json={"name": "FORMAT_C"}).status_code == 422
    assert client.post("/commands", json={"name": "../../x"}).status_code == 422
    naive = {"name": "PING", "run_at": "2026-12-23T18:00:00"}
    assert client.post("/commands", json=naive).status_code == 422
    # No Scenario run has this id.
    assert client.post("/commands?mission=7", json={"name": "PING"}).status_code == 409
    assert yamcs.issued == []


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/commands", {"name": "PING"}),
        ("/alarms/acknowledge", BATTERY),
    ],
)
def test_yamcss_own_reason_and_its_silence_reach_the_operator(client, yamcs, path, body):
    yamcs.refuses = "Value 900 is not in the range"
    refused = client.post(path, json=body)
    yamcs.unreachable = True
    silent = client.post(path, json=body)

    assert (refused.status_code, refused.json()["detail"]) == (409, "Value 900 is not in the range")
    assert (silent.status_code, silent.json()["detail"]) == (503, "Yamcs isn't responding.")


def test_an_alarm_is_acknowledged_shelved_and_unshelved(client, yamcs):
    answers = [
        client.post("/alarms/acknowledge", json={**BATTERY, "comment": " Seen, in eclipse "}),
        client.post("/alarms/acknowledge", json=BATTERY),
        client.post("/alarms/shelve", json={**BATTERY, "duration_ms": 900_000}),
        client.post("/alarms/unshelve", json=BATTERY),
    ]

    assert [answer.status_code for answer in answers] == [204] * 4
    assert [(action, settings) for _, action, settings in yamcs.alarm_changes] == [
        ("acknowledge", {"comment": "Seen, in eclipse"}),
        ("acknowledge", {}),
        ("shelve", {"shelveDuration": 900_000}),
        ("unshelve", {}),
    ]
    assert yamcs.alarm_changes[0][0].name == "/BALKAN2/BAT_SOC"


def test_an_alarm_on_no_processor_or_shelved_for_no_time_is_refused(client, yamcs):
    assert client.post("/alarms/unshelve", json={**BATTERY, "processor": "x"}).status_code == 422
    elsewhere = {**BATTERY, "name": "/x/../../queues/next-pass"}
    assert client.post("/alarms/unshelve", json=elsewhere).status_code == 422
    assert client.post("/alarms/shelve", json={**BATTERY, "duration_ms": 0}).status_code == 422
    assert yamcs.alarm_changes == []


class _RecordingYamcs(BaseHTTPRequestHandler):
    """Yamcs's HTTP API as far as the client uses it, keeping each change it is asked for."""

    asked: ClassVar[list[tuple[str, dict | None]]] = []

    def _answer(self, status: int, body: dict) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self) -> None:
        self._answer(200, {"commands": [{"id": "17-op-1"}]})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        self.asked.append((self.path, body))
        if self.path.endswith("/SET_MODE"):
            self._answer(400, {"msg": "Invalid argument"})
        else:
            self._answer(200, {"id": "18-op-2"})

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def recorded():
    _RecordingYamcs.asked = []
    server = HTTPServer(("127.0.0.1", 0), _RecordingYamcs)
    Thread(target=server.serve_forever, daemon=True).start()
    yield YamcsClient(f"http://127.0.0.1:{server.server_port}/yamcs", instance="thrax-test")
    server.shutdown()
    server.server_close()


def test_the_client_asks_yamcs_as_its_api_takes_it(recorded):
    realtime = "/yamcs/api/processors/thrax-test/realtime"
    run_at = datetime(2026, 12, 23, 18, tzinfo=UTC)

    assert recorded.issue("PING", {}, run_at, by=IVO) == "18-op-2"
    recorded.release_held("17-op-1")
    recorded.remove_held("17-op-1")
    alarm = ActiveAlarm(processor="dump", name="/yamcs/event/ops/command-failed", seq_num=2)
    recorded.change_alarm(alarm, "shelve", {"shelveDuration": 60_000})

    (issued_at, issued), *others = _RecordingYamcs.asked
    assert issued_at == f"{realtime}/commands/BALKAN2/PING"
    assert issued is not None
    assert issued["args"] == {}
    assert issued["extra"] == {
        "pus11ScheduleAt": {"type": "STRING", "stringValue": "2026-12-23T18:00:00.000Z"}
    }
    assert issued["origin"] == "operator-7f0c2f8e-3a55-4b3e-9d1a-0d2c5c3a9b11"
    assert queued_by(issued["origin"]) == IVO
    assert others == [
        (f"{realtime}/queues/next-pass/commands/17-op-1:accept", None),
        (f"{realtime}/queues/next-pass/commands/17-op-1:reject", None),
        (
            "/yamcs/api/processors/thrax-test/dump/alarms/yamcs/event/ops/command-failed/2:shelve",
            {"shelveDuration": 60_000},
        ),
    ]


def test_the_client_tells_a_refusal_from_silence(recorded):
    with pytest.raises(YamcsRefused, match="Invalid argument"):
        recorded.issue("SET_MODE", {"mode": "PARTY"}, None, by=IVO)
    with pytest.raises(YamcsRefused, match="isn't in the next-pass queue"):
        recorded.release_held("99-gone")
    nobody = YamcsClient("http://127.0.0.1:9/yamcs", timeout_s=1)
    with pytest.raises(YamcsUnreachable):
        nobody.issue("PING", {}, None, by=IVO)
    with pytest.raises(YamcsUnreachable):
        nobody.release_held("17-op-1")


def test_each_command_has_its_own_number_as_a_paused_clock_gives_them_one_time(recorded):
    recorded.issue("PING", {}, None, by=IVO)
    recorded.issue("PING", {}, None, by=IVO)

    first, second = [body["sequenceNumber"] for _, body in _RecordingYamcs.asked if body]
    assert second == first + 1
