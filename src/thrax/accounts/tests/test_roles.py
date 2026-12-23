"""Roles: holding them, acting as one at a time, and losing one while signed in."""

from thrax.accounts.tests.people import change, first_account, join
from thrax.accounts.tests.test_gate import NOTES, ask
from thrax.accounts.tests.test_signing_in import FIRST, MIRA

SCENARIO_RUNS = "/api/ops/scenario-runs"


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


def test_a_role_taken_away_while_acting_as_it_leaves_the_other_then_a_viewer(browser):
    with browser() as client:
        mira = first_account(client)
        ivo = join(mira, browser, "operator", "instructor")
        ivo.put("/session/role", json={"role": "instructor"})
        assert change(mira, "ivo", "operator") == 204
        assert acting(ivo) == ("operator", ["operator"])
        assert ivo.put("/session/role", json={"role": "instructor"}).status_code == 403

        assert change(mira, "ivo") == 204
        assert acting(ivo) == ("viewer", [])
        assert ask(ivo, "POST", NOTES).status_code == 403
        assert ask(ivo).status_code == 204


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
