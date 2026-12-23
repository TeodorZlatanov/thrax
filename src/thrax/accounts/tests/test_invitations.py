"""Invitations: made by an Account manager, and good for one account with their access."""

from concurrent.futures import ThreadPoolExecutor

import psycopg

from thrax.accounts.tests.people import (
    IVO,
    access,
    changes,
    first_account,
    invite,
    join,
    look,
    person,
)
from thrax.accounts.tests.test_signing_in import MIRA, who


def test_an_invitation_makes_one_account_with_its_access_and_signs_it_in(browser):
    with browser() as client:
        mira = first_account(client)
        token = invite(mira, "operator")
        other = browser()
        looked = other.post("/links/look", json={"token": token})
        joined = other.post("/links/join", json={**IVO, "token": token})
        again = browser().post("/links/join", json={**IVO, "username": "eva", "token": token})

        assert looked.json() == {
            "kind": "invitation",
            "invited_by": "Mira",
            "access": access("operator"),
        }
        assert joined.status_code == 201
        account = other.get("/session").json()["account"]
        assert (account["username"], account["roles"]) == ("ivo", ["operator"])
        assert (account["acting_as"], account["manages_accounts"]) == ("operator", False)
        assert again.status_code == 410
        assert mira.get("/invitations").json() == []


def test_two_people_using_one_invitation_at_once_make_one_account(browser):
    with browser() as client:
        token = invite(first_account(client), "operator")
        with ThreadPoolExecutor(4) as threads:
            answers = threads.map(
                lambda name: browser().post(
                    "/links/join", json={**IVO, "username": name, "token": token}
                ),
                ["ada", "ben", "cleo", "dan"],
            )
            assert sorted(answer.status_code for answer in answers) == [201, 410, 410, 410]


def test_a_taken_username_or_a_bad_field_leaves_the_invitation_working(browser):
    with browser() as client:
        token = invite(first_account(client))
        other = browser()
        for changed, field in (
            ({"username": "Mira"}, "username"),
            ({"username": "i"}, "username"),
            ({"name": " "}, "name"),
            ({"password": "short"}, "password"),
        ):
            refused = other.post("/links/join", json={**IVO, **changed, "token": token})
            assert refused.status_code == 422
            assert refused.json()["detail"]["field"] == field
        assert who(other) is None
        assert other.post("/links/join", json={**IVO, "token": token}).status_code == 201


def test_an_invitation_waits_until_it_is_cancelled_or_7_days_old(browser, clock):
    with browser() as client:
        mira = first_account(client)
        cancelled, aged = invite(mira, "instructor"), invite(mira, "operator")
        waiting = mira.get("/invitations").json()
        assert {each["made_by"] for each in waiting} == {"Mira"}
        assert not any("token" in key for each in waiting for key in each)

        instructor = next(each for each in waiting if each["access"]["is_instructor"])
        assert mira.delete(f"/invitations/{instructor['id']}").status_code == 204
        assert mira.delete(f"/invitations/{instructor['id']}").status_code == 204
        assert (look(browser(), cancelled), look(browser(), aged)) == (410, 200)
        clock.pass_by(days=7)
        assert look(browser(), aged) == 410

        mira.post("/session", json=MIRA)
        assert changes(mira) == [
            ("Mira", "created", "Mira"),
            ("Mira", "invitation-made", None),
            ("Mira", "invitation-made", None),
            ("Mira", "invitation-cancelled", None),
        ]


def test_an_invitation_isnt_a_password_link_or_the_other_way_round(browser):
    with browser() as client:
        mira = first_account(client)
        ivo = join(mira, browser)
        invitation = invite(mira)
        link = mira.post(f"/people/{person(mira, 'ivo')['id']}/password-link").json()["token"]
        other = browser()

        wrong = other.post(
            "/links/password", json={"token": invitation, "password": "another quiet night"}
        )
        assert wrong.status_code == 410
        crossed = other.post("/links/join", json={**IVO, "username": "eva", "token": link})
        assert crossed.status_code == 410
        assert who(ivo) == "ivo"


def test_joining_in_a_browser_signed_in_as_somebody_else_leaves_that_session(browser):
    with browser() as client:
        mira = first_account(client)
        token = invite(mira)
        kept = mira.cookies["thrax_session"]
        mira.post("/links/join", json={**IVO, "token": token})
        old = browser()
        old.cookies.set("thrax_session", kept)

        assert who(mira) == "ivo"
        assert who(old) is None


def test_the_database_keeps_no_link(browser, database_url):
    with browser() as client:
        token = invite(first_account(client), "operator")
        with psycopg.connect(database_url) as connection:
            rows = connection.execute("SELECT link::text FROM link").fetchall()

        assert len(rows) == 1
        assert token not in rows[0][0]
