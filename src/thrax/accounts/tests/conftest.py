"""The accounts service on an empty database, with a clock a test moves and fast hashes."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from thrax.accounts.app import create_app
from thrax.accounts.passwords import Passwords

ADDRESS = "http://localhost:8080"
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0"


class Clock:
    """A clock a test moves by hand."""

    def __init__(self) -> None:
        self.at = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.at

    def pass_by(self, **time: float) -> None:
        self.at += timedelta(**time)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def start_service(database_url, clock) -> Callable[[], Callable[..., TestClient]]:
    """Start the service, again if it ran before; the answer opens Thrax in a new browser."""

    def started() -> Callable[..., TestClient]:
        app = create_app(
            database_url=database_url,
            own_addresses=frozenset({ADDRESS}),
            now=clock,
            passwords=Passwords(PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)),
        )

        def opened(**headers: str) -> TestClient:
            return TestClient(
                app, base_url=ADDRESS, headers={"Origin": ADDRESS, "User-Agent": FIREFOX, **headers}
            )

        return opened

    return started


@pytest.fixture
def browser(start_service) -> Callable[..., TestClient]:
    """Open Thrax in a new browser: its own cookies, on Thrax's own page."""
    return start_service()
