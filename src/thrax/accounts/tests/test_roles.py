"""Roles: holding them, acting as one at a time, and losing one while signed in."""

import pytest

from thrax.accounts import set_roles
from thrax.accounts.tests.test_gate import NOTES, ask
from thrax.accounts.tests.test_signing_in import FIRST, MIRA

SCENARIO_RUNS = "/api/ops/scenario-runs"


@pytest.fixture
def give(database_url, monkeypatch, capsys):
    """Run `./manage.py set-roles`, and return its exit status and what it printed."""
    monkeypatch.setenv("THRAX_ACCOUNTS_DATABASE_URL", database_url)

    def run(*arguments: str) -> tuple[int, str]:
        status = set_roles.main(list(arguments))
        printed = capsys.readouterr()
        return status, printed.out + printed.err

    return run


def acting(client) -> tuple[str, list[str]]:
    account = client.get("/session").json()["account"]
    return account["acting_as"], account["roles"]


def test_the_first_account_holds_both_roles_and_starts_as_operator(browser):
    with browser() as client:
        client.post("/first-account", json=FIRST)

        assert acting(client) == ("operator", ["operator", "instructor"])


def test_someone_with_both_acts_as_one_at_a_time_in_every_window(browser):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        assert ask(client, "POST", SCENARIO_RUNS).status_code == 403
        assert ask(client, "POST", NOTES).status_code == 204

        assert client.put("/session/role", json={"role": "instructor"}).status_code == 200
        assert ask(client, "POST", SCENARIO_RUNS).headers["x-thrax-role"] == "instructor"
        refused = ask(client, "POST", NOTES)

    assert refused.status_code == 403
    assert refused.json()["detail"] == {
        "problem": "Only an Operator can do this.",
        "needs": "operator",
    }


def test_each_browser_acts_as_its_own_role(browser):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        other = browser()
        other.post("/session", json=MIRA)
        other.put("/session/role", json={"role": "instructor"})

        assert acting(client)[0] == "operator"
        assert acting(other)[0] == "instructor"


def test_a_role_taken_away_is_gone_at_the_next_request(browser, give):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        client.put("/session/role", json={"role": "instructor"})
        assert give("Mira", "operator") == (
            0,
            "mira: Viewer, Operator, from the next request on.\n",
        )
        assert acting(client) == ("operator", ["operator"])
        assert client.put("/session/role", json={"role": "instructor"}).status_code == 403

        give("mira")
        assert acting(client) == ("viewer", [])
        assert ask(client, "POST", NOTES).status_code == 403
        assert ask(client).status_code == 204


def test_nobody_acts_as_a_role_that_isnt_one_or_signed_out(browser):
    with browser() as client:
        assert client.put("/session/role", json={"role": "operator"}).status_code == 401
        client.post("/first-account", json=FIRST)
        assert client.put("/session/role", json={"role": "viewer"}).status_code == 403
        assert client.put("/session/role", json={"role": "admin"}).status_code == 422
        elsewhere = client.put(
            "/session/role",
            json={"role": "instructor"},
            headers={"Origin": "http://localhost:3000"},
        )
        assert elsewhere.status_code == 403


def test_roles_are_given_only_to_an_account_and_only_the_two(browser, give):
    with browser() as client:
        client.post("/first-account", json=FIRST)

        assert give("ivo", "operator") == (1, "No active account has the username ivo.\n")
        assert give("mira", "admin")[0] == 2
        assert give()[0] == 2
        assert acting(client)[1] == ["operator", "instructor"]
