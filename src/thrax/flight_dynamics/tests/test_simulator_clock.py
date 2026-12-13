import socket
import time
from datetime import UTC, datetime

import httpx2

from thrax.flight_dynamics.sim_clock import SimulatorClock


def unused_local_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_an_unreachable_simulator_gives_the_fallback_clock():
    clock = SimulatorClock(f"http://127.0.0.1:{unused_local_port()}/clock")

    assert clock.read().source == "fallback"


def test_after_a_failure_it_answers_from_its_own_utc_without_asking_the_simulator_again(
    monkeypatch,
):
    clock = SimulatorClock(f"http://127.0.0.1:{unused_local_port()}/clock", retry_after_s=60)
    clock.read()
    requests = []
    monkeypatch.setattr("httpx2.get", lambda *args, **kwargs: requests.append(args))

    started = time.monotonic()
    reading = clock.read()

    assert reading.source == "fallback"
    assert requests == []
    assert time.monotonic() - started < 0.05


def test_told_to_retry_it_asks_the_simulator_at_once(monkeypatch):
    clock = SimulatorClock(f"http://127.0.0.1:{unused_local_port()}/clock", retry_after_s=60)
    clock.read()
    answer = httpx2.Response(
        200,
        json={"utc": "2026-10-29T23:40:00+00:00"},
        request=httpx2.Request("GET", "http://sim/clock"),
    )
    monkeypatch.setattr("httpx2.get", lambda *args, **kwargs: answer)

    clock.retry_now()
    reading = clock.read()

    assert reading.source == "sim"
    assert reading.utc == datetime(2026, 10, 29, 23, 40, tzinfo=UTC)
