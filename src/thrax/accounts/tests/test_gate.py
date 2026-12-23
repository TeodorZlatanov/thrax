"""The gate: what the proxy is told about a request before any service sees it."""

import pytest

from thrax.accounts.tests.conftest import ADDRESS
from thrax.accounts.tests.test_signing_in import FIRST

NOTES = "/api/ops/logbook/notes"


def ask(client, method="GET", uri="/api/ops/logbook", **headers):
    return client.get(
        "/check",
        headers={"X-Forwarded-Method": method, "X-Forwarded-Uri": uri, **headers},
        follow_redirects=False,
    )


@pytest.mark.parametrize("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])
def test_signed_out_nothing_is_let_through(browser, method):
    with browser() as client:
        assert ask(client, method).status_code == 401


def test_signed_in_a_request_goes_on_with_the_account_it_is_from(browser):
    with browser() as client:
        account = client.post("/first-account", json=FIRST).json()["account"]
        answer = ask(client, "POST", NOTES)

    assert answer.status_code == 204
    assert answer.headers["x-thrax-account"] == account["id"]
    assert answer.headers["x-thrax-role"] == "operator"


def test_signed_in_another_sites_request_is_refused(browser):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        # Another port of localhost is the same site to a cookie, so it is sent along.
        change = ask(client, "POST", Origin="http://localhost:3000")
        live_link = ask(client, uri="/yamcs/api/websocket", Origin="http://localhost:3000")
        own_live_link = ask(client, uri="/yamcs/api/websocket", Origin=ADDRESS)
        del client.headers["Origin"]
        change_from_nowhere = ask(client, "POST")
        page = ask(client)

    assert (change.status_code, live_link.status_code) == (403, 403)
    assert change_from_nowhere.status_code == 403
    assert (own_live_link.status_code, page.status_code) == (204, 204)


def test_a_page_opened_signed_out_leads_to_signing_in_and_back(browser):
    with browser() as client:
        page = ask(client, uri="/yamcs/links?c=thrax", Accept="text/html,*/*")

    assert page.status_code == 303
    assert page.headers["location"] == "/?then=%2Fyamcs%2Flinks%3Fc%3Dthrax"


def test_a_made_up_or_ended_session_is_not_let_through(browser):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        kept = client.cookies["thrax_session"]
        client.delete("/session")
        for token in (kept, "made-up", ""):
            assert ask(client, Cookie=f"thrax_session={token}").status_code == 401
