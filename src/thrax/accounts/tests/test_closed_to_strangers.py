"""Every endpoint of the accounts service asks for a session, but the few that give one.

The gate doesn't stand in front of this service, so an endpoint added here is checked by this.
"""

import re

import pytest
from fastapi.routing import APIRoute

from thrax.accounts.app import app
from thrax.accounts.rules import READING
from thrax.accounts.tests.people import first_account

OPEN = {
    "GET /health",
    "GET /session",
    "POST /session",
    "DELETE /session",
    "POST /first-account",
    "POST /links/look",
    "POST /links/password",
    "POST /links/join",
    # The proxy's own question, which it never passes on from a browser.
    "GET /check",
}
NOBODY = "00000000-0000-0000-0000-000000000000"


def _routes(routes) -> set[str]:
    found = set()
    for route in routes:
        inner = getattr(route, "original_router", None)
        if inner is not None:
            found |= _routes(inner.routes)
            continue
        assert isinstance(route, APIRoute), route
        found |= {f"{method} {route.path}" for method in route.methods}
    return found


ACTIONS = sorted(_routes(app.routes))


def test_the_open_ones_exist():
    assert set(ACTIONS) >= OPEN
    assert len(ACTIONS) > len(OPEN) + 10


@pytest.mark.parametrize("action", [each for each in ACTIONS if each not in OPEN])
def test_the_rest_ask_for_a_session(browser, action):
    method, path = action.split()
    with browser() as client:
        first_account(client)
        answer = browser().request(
            method, re.sub(r"{[^}]+}", NOBODY, path), json={"role": "operator"}
        )

        assert answer.status_code == 401


@pytest.mark.parametrize("action", [each for each in ACTIONS if each.split()[0] not in READING])
def test_no_change_is_taken_from_another_site(browser, action):
    method, path = action.split()
    with browser() as client:
        first_account(client)
        answer = client.request(
            method,
            re.sub(r"{[^}]+}", NOBODY, path),
            json={},
            headers={"Origin": "http://localhost:3000"},
        )

        assert answer.status_code == 403
