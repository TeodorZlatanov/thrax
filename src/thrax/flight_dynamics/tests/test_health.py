from datetime import timedelta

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


def test_health_reports_ok(tmp_path):
    app = create_app(
        celestrak=FakeCelesTrak(RECORDED_ELEMENT_SET),
        store_folder=tmp_path,
        sim_clock=FakeSimClock(RECORDED_EPOCH + timedelta(hours=1)),
        pass_finder=no_passes,
        eclipse_finder=no_eclipses,
    )

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok"}
