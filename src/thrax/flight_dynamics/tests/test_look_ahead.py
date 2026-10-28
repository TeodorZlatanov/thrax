from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from thrax.flight_dynamics.app import create_app
from thrax.flight_dynamics.tests.fakes import (
    RECORDED_ELEMENT_SET,
    RECORDED_EPOCH,
    FakeCelesTrak,
    FakeSimClock,
    no_eclipses,
    no_passes,
)

AN_HOUR_AFTER_EPOCH = RECORDED_EPOCH + timedelta(hours=1)
THREE_HOURS_20 = timedelta(hours=3, minutes=20)


def flight_dynamics(store, clock):
    app = create_app(
        celestrak=FakeCelesTrak(RECORDED_ELEMENT_SET),
        store_folder=store,
        sim_clock=clock,
        pass_finder=no_passes,
        eclipse_finder=no_eclipses,
    )
    return TestClient(app)


def test_a_look_ahead_state_is_the_state_at_sim_clock_time_plus_the_offset(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        ahead = client.get("/spacecraft-state", params={"offset_s": 12_000}).json()
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH + THREE_HOURS_20)) as client:
        then = client.get("/spacecraft-state").json()

    assert ahead["sim_clock_utc"] == "2026-10-28T00:00:01.327680Z"
    assert ahead["offset_s"] == 12_000
    assert then["offset_s"] == 0
    for value in ("latitude_deg", "longitude_deg", "altitude_km", "subsolar_longitude_deg"):
        assert ahead[value] == pytest.approx(then[value]), value


def test_a_look_ahead_track_is_centred_on_sim_clock_time_plus_the_offset(tmp_path):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        track = client.get("/track", params={"offset_s": 12_000}).json()

    assert track["sim_clock_utc"] == "2026-10-28T00:00:01.327680Z"
    assert track["offset_s"] == 12_000
    assert track["computed_for_utc"] == "2026-10-28T03:20:01.327680Z"


@pytest.mark.parametrize("endpoint", ["/spacecraft-state", "/track"])
@pytest.mark.parametrize("offset_s", [-1, 86_401])
def test_a_look_ahead_outside_now_to_24_hours_is_refused(tmp_path, endpoint, offset_s):
    with flight_dynamics(tmp_path, FakeSimClock(AN_HOUR_AFTER_EPOCH)) as client:
        answer = client.get(endpoint, params={"offset_s": offset_s})

    assert answer.status_code == 422
