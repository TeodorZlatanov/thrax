import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from thrax.sim.app import create_app

STATE_FILE_NAME = "clock-state.json"


def real_utc() -> datetime:
    return datetime.now(UTC)


def read_state(folder: Path) -> dict:
    return json.loads((folder / STATE_FILE_NAME).read_text())


def test_live_clock_reports_utc_within_one_second_of_real_time(tmp_path):
    with TestClient(
        create_app(state_folder=tmp_path, orbit_data_folder=tmp_path, now=real_utc)
    ) as client:
        reading = client.get("/clock").json()

    reported = datetime.fromisoformat(reading["utc"])
    assert reported.tzinfo == UTC
    assert abs((reported - datetime.now(UTC)).total_seconds()) < 1
    assert reading["mode"] == "live"
    assert reading["day_of_year"] == reported.timetuple().tm_yday


def test_starting_writes_the_live_mission_state_file(tmp_path):
    now = datetime(2026, 10, 28, 12, 0, tzinfo=UTC)

    with TestClient(create_app(state_folder=tmp_path, orbit_data_folder=tmp_path, now=lambda: now)):
        state = read_state(tmp_path)

    assert state["live_mission_start"] == "2026-05-03"
    assert datetime.fromisoformat(state["saved_at"]) == now


def test_after_a_day_switched_off_the_clock_reports_today_and_the_state_is_rewritten(tmp_path):
    yesterday = datetime(2026, 10, 27, 12, 0, tzinfo=UTC)
    today = yesterday + timedelta(days=1)
    (tmp_path / STATE_FILE_NAME).write_text(
        json.dumps({"live_mission_start": "2026-05-03", "saved_at": yesterday.isoformat()})
    )

    with TestClient(
        create_app(state_folder=tmp_path, orbit_data_folder=tmp_path, now=lambda: today)
    ) as client:
        reading = client.get("/clock").json()
        state = read_state(tmp_path)

    assert datetime.fromisoformat(reading["utc"]) == today
    assert state["live_mission_start"] == "2026-05-03"
    assert datetime.fromisoformat(state["saved_at"]) == today


def test_a_corrupt_state_file_starts_a_fresh_live_mission(tmp_path, caplog):
    now = datetime(2026, 10, 28, 12, 0, tzinfo=UTC)
    (tmp_path / STATE_FILE_NAME).write_text("{not json")

    with TestClient(
        create_app(state_folder=tmp_path, orbit_data_folder=tmp_path, now=lambda: now)
    ) as client:
        assert client.get("/clock").status_code == 200
        state = read_state(tmp_path)

    assert state["live_mission_start"] == "2026-05-03"
    assert "fresh Live Mission" in caplog.text


def test_the_state_is_saved_again_while_running(tmp_path):
    times = iter(
        datetime(2026, 10, 28, 12, 0, tzinfo=UTC) + timedelta(minutes=n) for n in range(10_000)
    )

    with TestClient(
        create_app(
            state_folder=tmp_path,
            orbit_data_folder=tmp_path,
            now=lambda: next(times),
            save_every=timedelta(seconds=0.01),
        )
    ):
        first = read_state(tmp_path)["saved_at"]
        deadline = time.monotonic() + 2
        while read_state(tmp_path)["saved_at"] == first and time.monotonic() < deadline:
            time.sleep(0.01)

        assert read_state(tmp_path)["saved_at"] != first


def test_the_live_mission_clock_cannot_be_set_through_the_api(tmp_path):
    with TestClient(
        create_app(state_folder=tmp_path, orbit_data_folder=tmp_path, now=real_utc)
    ) as client:
        assert client.put("/clock", json={"mode": "paused"}).status_code == 405
        assert client.post("/clock", json={"rate": 10}).status_code == 405
