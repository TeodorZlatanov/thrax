"""The pass log: each Pass's totals and best margins, newest first, kept through a restart."""

import random
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.stations.app import create_app
from thrax.stations.pass_log import PASS_LOG_FILE_NAME, LoggedPass, PassLog
from thrax.stations.simulator_position import PositionReading
from thrax.stations.tests.test_emulator import (
    COMMAND,
    FAR_KM,
    FRAME,
    NOW,
    PLANA,
    PLYACHKA,
    STATIONS,
    TRANSMITTER,
    UPLINK_RADIO,
    FakeYamcs,
    antipode,
    emulator_for,
    overhead,
)


def app_on(folder, read_position=lambda: None):
    return create_app(
        stations=STATIONS,
        transmitter=TRANSMITTER,
        draws=random.Random(0),
        read_position=read_position,
        yamcs_link=FakeYamcs(),
        frames_port=None,
        uplink_radio=UPLINK_RADIO,
        simulator_link=FakeYamcs(),
        commands_port=None,
        pass_log=PassLog(folder),
        now=lambda: NOW,
        position_every_s=0.01,
    )


def logged(station_id: str, los_minutes: int, *, cut: bool = False) -> LoggedPass:
    los = NOW + timedelta(minutes=los_minutes)
    return LoggedPass(
        station_id=station_id,
        station_name=station_id.title(),
        aos=los - timedelta(minutes=8),
        los=los,
        frames_received=40,
        frames_lost=2,
        command_frames_sent=0,
        best_link_margin_db=12.5,
        best_uplink_margin_db=None,
        cut=cut,
    )


def test_a_pass_is_logged_at_los_and_a_restarted_emulator_serves_it(tmp_path):
    emulator = emulator_for([PLANA], FakeYamcs(), 0.5, 0.0, 0.5, log_pass=PassLog(tmp_path).append)
    aos = NOW
    overhead_at = NOW + timedelta(seconds=1)
    los = NOW + timedelta(seconds=2)

    emulator.update_position(aos, overhead(PLANA, aos, altitude_km=FAR_KM))
    emulator.receive(FRAME, aos)
    emulator.receive(FRAME, aos)
    emulator.update_position(overhead_at, overhead(PLANA, overhead_at))
    [closest] = emulator.links(overhead_at)
    emulator.uplink(COMMAND, overhead_at)
    emulator.update_position(los, antipode(overhead(PLANA, los)))

    with TestClient(app_on(tmp_path)) as client:
        [answer] = client.get("/passes").json()

    assert closest.uplink is not None
    assert answer == {
        "station_id": "plana",
        "station_name": PLANA.name,
        "aos": "2026-10-29T09:00:00Z",
        "los": "2026-10-29T09:00:02Z",
        "frames_received": 1,
        "frames_lost": 1,
        "command_frames_sent": 1,
        "best_link_margin_db": pytest.approx(closest.budget.link_margin_db),
        "best_uplink_margin_db": pytest.approx(closest.uplink.budget.link_margin_db),
        "best_sband_margin_db": None,
        "cut": False,
    }


def test_the_best_margin_is_the_highest_at_any_position_not_the_last(tmp_path):
    log = PassLog(tmp_path)
    emulator = emulator_for([PLANA], FakeYamcs(), log_pass=log.append)
    closest_at = NOW + timedelta(seconds=1)
    far_at = NOW + timedelta(seconds=2)

    emulator.update_position(NOW, overhead(PLANA, NOW, altitude_km=FAR_KM))
    emulator.update_position(closest_at, overhead(PLANA, closest_at))
    [closest] = emulator.links(closest_at)
    emulator.update_position(far_at, overhead(PLANA, far_at, altitude_km=FAR_KM))
    [far] = emulator.links(far_at)
    emulator.update_position(far_at, antipode(overhead(PLANA, far_at)))

    [answer] = log.newest(10)
    assert far.budget.link_margin_db < closest.budget.link_margin_db
    assert answer.best_link_margin_db == pytest.approx(closest.budget.link_margin_db)


def test_a_receive_only_station_logs_no_uplink_margin(tmp_path):
    log = PassLog(tmp_path)
    emulator = emulator_for([PLYACHKA], FakeYamcs(), log_pass=log.append)

    emulator.update_position(NOW, overhead(PLYACHKA, NOW))
    emulator.update_position(NOW, antipode(overhead(PLYACHKA, NOW)))

    [answer] = log.newest(10)
    assert answer.station_id == "satnogs-4111"
    assert answer.best_uplink_margin_db is None


def test_passes_come_newest_first_and_the_limit_is_capped(tmp_path):
    log = PassLog(tmp_path)
    for station_id, los_minutes in [("plana", 0), ("svalbard", 200), ("dubbo", 100)]:
        log.append(logged(station_id, los_minutes))

    with TestClient(app_on(tmp_path)) as client:
        newest = client.get("/passes", params={"limit": 2}).json()
        everything = client.get("/passes").json()
        too_many = client.get("/passes", params={"limit": 101})

    assert [answer["station_id"] for answer in newest] == ["svalbard", "dubbo"]
    assert len(everything) == 3
    assert too_many.status_code == 422


def test_a_clean_stop_logs_the_pass_in_progress_as_cut(tmp_path):
    reading = PositionReading(utc=NOW, teme=overhead(PLANA, NOW))

    with TestClient(app_on(tmp_path, lambda: reading)):
        time.sleep(0.1)

    by_station = {answer.station_id: answer for answer in PassLog(tmp_path).newest(10)}
    assert by_station["plana"].cut
    assert by_station["plana"].los == NOW


def test_without_a_file_the_log_is_empty_and_an_unreadable_line_is_skipped(tmp_path):
    log = PassLog(tmp_path)
    assert log.newest(10) == []

    log.append(logged("plana", 0))
    with (tmp_path / PASS_LOG_FILE_NAME).open("a") as file:
        file.write('{"station_id": "half a line\n')
    log.append(logged("svalbard", 100, cut=True))

    assert [(answer.station_id, answer.cut) for answer in log.newest(10)] == [
        ("svalbard", True),
        ("plana", False),
    ]
