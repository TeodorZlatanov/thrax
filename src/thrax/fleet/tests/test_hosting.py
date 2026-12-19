"""Hosting one app per spacecraft: starting, stopping and failing one leaves the others alone."""

import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from thrax.fleet.hosting import fleet_app
from thrax.fleet.registry import BALKAN_1, BALKAN_2, Fleet, FleetSpacecraft, first_fleet

NOW = datetime(2026, 12, 19, 10, tzinfo=UTC)


def _build(events: list[str]) -> Callable[[FleetSpacecraft], FastAPI]:
    def build(spacecraft: FleetSpacecraft) -> FastAPI:
        @asynccontextmanager
        async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
            events.append(f"start {spacecraft.norad_id}")
            yield
            events.append(f"stop {spacecraft.norad_id}")

        app = FastAPI(lifespan=lifespan)

        @app.get("/name")
        def name() -> str:
            return spacecraft.name

        return app

    return build


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline, "It never happened"
        time.sleep(0.01)


def test_each_spacecraft_answers_under_its_own_number() -> None:
    app = fleet_app(title="test", read_fleet=lambda: first_fleet(NOW), build=_build([]))

    with TestClient(app) as client:
        assert client.get(f"/{BALKAN_2}/name").json() == "BALKAN-2-SIM"
        assert client.get(f"/{BALKAN_1}/name").json() == "BALKAN-1-SIM"
        assert client.get("/69903/name").status_code == 404
        assert client.get("/name").status_code == 404


def test_one_is_added_and_retired_while_the_other_runs_on() -> None:
    events: list[str] = []
    fleet: Fleet = first_fleet(NOW)[:1]
    app = fleet_app(
        title="test", read_fleet=lambda: fleet, build=_build(events), check_every_s=0.01
    )

    with TestClient(app) as client:
        fleet = first_fleet(NOW)
        _until(lambda: client.get(f"/{BALKAN_1}/name").status_code == 200)
        fleet = [fleet[0], fleet[1].model_copy(update={"retired_at": NOW})]
        _until(lambda: client.get(f"/{BALKAN_1}/name").status_code == 404)
        assert client.get(f"/{BALKAN_2}/name").status_code == 200
        assert events == [f"start {BALKAN_2}", f"start {BALKAN_1}", f"stop {BALKAN_1}"]

    assert events[-1] == f"stop {BALKAN_2}"


def test_one_that_cannot_start_leaves_the_others_up() -> None:
    build_one = _build([])

    def build(spacecraft: FleetSpacecraft) -> FastAPI:
        if spacecraft.norad_id == BALKAN_2:
            raise ValueError("No figures")
        return build_one(spacecraft)

    app = fleet_app(title="test", read_fleet=lambda: first_fleet(NOW), build=build)

    with TestClient(app) as client:
        assert client.get(f"/{BALKAN_2}/name").status_code == 404
        assert client.get(f"/{BALKAN_1}/name").status_code == 200


def test_an_unreadable_fleet_changes_nothing() -> None:
    fleet: Fleet | None = first_fleet(NOW)
    app = fleet_app(title="test", read_fleet=lambda: fleet, build=_build([]), check_every_s=0.01)

    with TestClient(app) as client:
        fleet = None
        time.sleep(0.1)
        assert client.get(f"/{BALKAN_2}/name").status_code == 200
