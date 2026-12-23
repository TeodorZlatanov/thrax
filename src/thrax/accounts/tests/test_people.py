"""What an Account manager does with others' accounts, and what nobody may do with them."""

from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from thrax.accounts.tests.people import (
    IVO,
    access,
    act,
    change,
    changes,
    first_account,
    invite,
    join,
    look,
    person,
)
from thrax.accounts.tests.test_gate import NOTES, ask
from thrax.accounts.tests.test_signing_in import MIRA, who


@pytest.fixture
def mira(browser):
    """Mira's browser: hers is the first account, which manages the others."""
    with browser() as client:
        yield first_account(client)


def test_everyone_is_listed_with_their_access_and_when_they_were_last_seen(mira, browser, clock):
    join(mira, browser, "operator")
    clock.pass_by(minutes=5)
    mira.get("/session")

    ivo, first = mira.get("/people").json()
    assert (ivo["name"], ivo["access"], ivo["active"]) == ("Ivo", access("operator"), True)
    assert first["access"] == access("operator", "instructor", "manager")
    assert ivo["last_seen_at"] == "2026-12-23T09:00:00Z"
    assert first["last_seen_at"] == "2026-12-23T09:05:00Z"
    assert "password" not in str(ivo)


def test_a_changed_role_holds_at_the_next_request(mira, browser):
    ivo = join(mira, browser, "operator")
    assert ask(ivo, "POST", NOTES).status_code == 204

    assert change(mira, "ivo") == 204
    assert ask(ivo, "POST", NOTES).status_code == 403
    assert change(mira, "ivo", "operator", "manager") == 204
    assert ask(ivo, "POST", NOTES).status_code == 204
    assert ivo.get("/people").status_code == 200


def test_a_change_from_what_they_no_longer_hold_is_refused(mira, browser):
    join(mira, browser, "operator")
    ivo = person(mira, "ivo")
    assert change(mira, "ivo", "instructor") == 204
    stale = mira.put(
        f"/people/{ivo['id']}/access",
        json={"was": ivo["access"], "becomes": access("operator", "manager")},
    )

    assert stale.status_code == 409
    assert stale.json()["detail"] == "This account changed. Check it and save again."
    assert person(mira, "ivo")["access"] == access("instructor")


def test_deactivating_ends_every_session_at_once_and_reactivating_gives_the_roles_back(
    mira, browser
):
    ivo = join(mira, browser, "operator")
    assert act(mira, "ivo", "deactivate") == 204

    assert ask(ivo).status_code == 401
    credentials = {"username": "ivo", "password": IVO["password"]}
    refused = ivo.post("/session", json=credentials)
    assert (refused.status_code, refused.json()["detail"]) == (401, "Wrong username or password.")
    assert act(mira, "ivo", "deactivate") == 409

    assert act(mira, "ivo", "reactivate") == 204
    assert who(ivo) is None
    assert ivo.post("/session", json=credentials).json()["account"]["roles"] == ["operator"]


def test_nobody_changes_their_own_access_or_shuts_themselves_out(mira, browser):
    def refusals(client, username) -> set[str]:
        me = person(client, username)
        chosen = {"was": me["access"], "becomes": access("operator")}
        answers = [
            client.put(f"/people/{me['id']}/access", json=chosen),
            client.post(f"/people/{me['id']}/deactivate"),
            client.post(f"/people/{me['id']}/erase", json={"username": username}),
        ]
        assert {answer.status_code for answer in answers} == {409}
        return {answer.json()["detail"] for answer in answers}

    assert refusals(mira, "mira") == {
        "Thrax needs an Account manager. Give someone else the permission first."
    }
    ivo = join(mira, browser, "manager")
    assert refusals(ivo, "ivo") == {"Another Account manager has to change yours."}
    assert mira.post(f"/people/{person(mira, 'mira')['id']}/password-link").status_code == 409


def test_two_managers_shutting_each_other_out_at_once_leave_one(mira, browser):
    ivo = join(mira, browser, "manager")
    ids = {name: person(mira, name)["id"] for name in ("mira", "ivo")}
    with ThreadPoolExecutor(2) as threads:
        answers = [
            threads.submit(mira.post, f"/people/{ids['ivo']}/deactivate"),
            threads.submit(ivo.post, f"/people/{ids['mira']}/deactivate"),
        ]
        statuses = sorted(answer.result().status_code for answer in answers)

    assert statuses[0] == 204
    assert statuses[1] in (401, 403)
    assert sorted([who(mira) is None, who(ivo) is None]) == [False, True]


def test_someone_who_loses_the_permission_leaves_no_way_in_behind(mira, browser):
    ivo = join(mira, browser, "manager")
    kept = invite(ivo, "manager")
    link = ivo.post(f"/people/{person(mira, 'mira')['id']}/password-link").json()["token"]
    assert change(mira, "ivo") == 204

    for token in (kept, link):
        assert look(browser(), token) == 410
    assert ivo.get("/people").status_code == 403
    assert ("Mira", "invitation-cancelled", None) in changes(mira)


def test_a_new_password_link_replaces_the_last_and_ends_with_the_account(mira, browser):
    join(mira, browser)
    make = f"/people/{person(mira, 'ivo')['id']}/password-link"
    first, second = (mira.post(make).json()["token"] for _ in range(2))
    assert (look(browser(), first), look(browser(), second)) == (410, 200)

    act(mira, "ivo", "deactivate")
    assert mira.post(make).status_code == 404
    act(mira, "ivo", "reactivate")
    assert look(browser(), second) == 410


def test_erasing_leaves_only_the_id_and_former_user(mira, browser, database_url):
    join(mira, browser, "operator")
    who_was = person(mira, "ivo")["id"]
    assert act(mira, "ivo", "erase", username="ivo") == 409
    act(mira, "ivo", "deactivate")
    assert act(mira, "ivo", "erase", username="eva") == 409
    assert act(mira, "ivo", "erase", username=" Ivo ") == 204

    assert [each["username"] for each in mira.get("/people").json()] == ["mira"]
    assert mira.post(f"/people/{who_was}/reactivate").status_code == 404
    newest = mira.get("/changes").json()[0]
    assert (newest["kind"], newest["account"]) == ("erased", {"name": None})
    with psycopg.connect(database_url) as connection:
        kept = connection.execute(
            "SELECT name, username, password_hash, is_operator, active FROM account WHERE id = %s",
            (who_was,),
        ).fetchone()
        assert kept == (None, None, None, False, False)
        for table in ("session", "link"):
            left = connection.execute(
                f"SELECT count(*) FROM {table} WHERE account_id = %s",
                (who_was,),
            ).fetchone()
            assert left == (0,)

    # The username is free again, for a person with no link to the first.
    again = join(mira, browser)
    assert again.get("/session").json()["account"]["id"] != who_was


def test_every_change_is_listed_newest_first_a_page_at_a_time(mira, browser):
    join(mira, browser, "operator")
    change(mira, "ivo", "instructor")
    act(mira, "ivo", "deactivate")
    act(mira, "ivo", "reactivate")
    assert changes(mira) == [
        ("Mira", "created", "Mira"),
        ("Mira", "invitation-made", None),
        ("Ivo", "joined", "Ivo"),
        ("Mira", "roles-changed", "Ivo"),
        ("Mira", "deactivated", "Ivo"),
        ("Mira", "reactivated", "Ivo"),
    ]

    for _ in range(50):
        invite(mira)
    newest = mira.get("/changes").json()
    older = mira.get("/changes", params={"before": newest[-1]["id"]}).json()
    assert (len(newest), len(older)) == (50, 6)
    assert older[2]["access"] == access("instructor")


def test_only_a_manager_reaches_the_accounts_whatever_role_they_act_as(mira, browser):
    ivo = join(mira, browser, "operator", "instructor")
    for client, status in ((ivo, 403), (browser(), 401)):
        assert client.get("/people").status_code == status
        assert client.get("/changes").status_code == status
        assert client.get("/invitations").status_code == status
        assert client.post("/invitations", json=access("manager")).status_code == status
        assert client.post(f"/people/{person(mira, 'mira')['id']}/deactivate").status_code == status

    mira.put("/session/role", json={"role": "instructor"})
    assert mira.get("/people").status_code == 200
    assert mira.post("/session", json=MIRA).status_code == 200


def test_everyone_signed_in_reads_the_names_and_an_erased_one_is_gone(mira, browser):
    ivo = join(mira, browser)
    eva = join(mira, browser, username="eva", name="Eva")
    ids = {name: person(mira, name)["id"] for name in ("mira", "ivo", "eva")}
    mira.put("/me/name", json={"name": "Mira Nova"})
    act(mira, "eva", "deactivate")

    def names() -> dict[str, str]:
        return {each["id"]: each["name"] for each in ivo.get("/names").json()}

    assert names() == {ids["mira"]: "Mira Nova", ids["ivo"]: "Ivo", ids["eva"]: "Eva"}
    act(mira, "eva", "erase", username="eva")
    assert ids["eva"] not in names()
    assert eva.get("/names").status_code == 401
