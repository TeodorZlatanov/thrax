"""What everyone does with their own account: its name, its password, and its sessions."""

import pytest

from thrax.accounts.tests.people import IVO, first_account, join, person
from thrax.accounts.tests.test_signing_in import MIRA, PASSWORD, who

NEW = "a second quiet night"


@pytest.fixture
def mira(browser):
    with browser() as client:
        yield first_account(client)


@pytest.fixture
def elsewhere(mira, browser):
    """Mira signed in on another browser too."""
    other = browser(**{"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/143.0"})
    other.post("/session", json=MIRA)
    return other


def test_a_new_name_shows_everywhere(mira):
    assert mira.put("/me/name", json={"name": " Mira Nova "}).status_code == 204
    assert mira.get("/session").json()["account"]["name"] == "Mira Nova"
    assert mira.get("/changes").json()[0]["kind"] == "name-changed"
    assert mira.get("/changes").json()[1]["account"] == {"name": "Mira Nova"}

    refused = mira.put("/me/name", json={"name": "  "})
    assert (refused.status_code, refused.json()["detail"]["field"]) == (422, "name")


def test_a_new_password_signs_out_everywhere_else(mira, elsewhere):
    changed = mira.put("/me/password", json={"current": PASSWORD, "password": NEW})

    assert changed.status_code == 204
    assert (who(mira), who(elsewhere)) == ("mira", None)
    assert elsewhere.post("/session", json=MIRA).status_code == 401
    assert elsewhere.post("/session", json={**MIRA, "password": NEW}).status_code == 200


def test_a_new_password_ends_an_open_password_link(mira, browser):
    ivo = join(mira, browser)
    link = mira.post(f"/people/{person(mira, 'ivo')['id']}/password-link").json()["token"]
    ivo.put("/me/password", json={"current": IVO["password"], "password": NEW})

    assert browser().post("/links/look", json={"token": link}).status_code == 410


def test_a_wrong_current_password_counts_as_a_try_and_a_bad_new_one_doesnt(mira, browser):
    for _ in range(3):
        bad = mira.put("/me/password", json={"current": PASSWORD, "password": "short"})
        assert (bad.status_code, bad.json()["detail"]["field"]) == (422, "password")
    for _ in range(10):
        wrong = mira.put("/me/password", json={"current": "a guess", "password": NEW})
        assert wrong.json()["detail"] == {
            "field": "current",
            "problem": "That isn't your current password.",
        }
    locked = mira.put("/me/password", json={"current": PASSWORD, "password": NEW})

    assert locked.status_code == 429
    assert int(locked.headers["retry-after"]) > 0
    assert browser().post("/session", json=MIRA).status_code == 429
    assert who(mira) == "mira"


def test_the_places_signed_in_are_listed_and_ended_one_or_all(mira, elsewhere, browser):
    third = browser()
    third.post("/session", json=MIRA)
    here, *others = mira.get("/me/sessions").json()
    assert (here["this_browser"], here["browser"]) == (True, "Firefox on Linux")
    assert len(others) == 2
    assert not any(each["this_browser"] for each in others)

    windows = next(each for each in others if each["browser"] == "Chrome on Windows")
    assert mira.delete(f"/me/sessions/{windows['id']}").status_code == 204
    assert (who(elsewhere), who(third), who(mira)) == (None, "mira", "mira")
    assert mira.delete("/me/sessions").status_code == 204
    assert (who(third), who(mira)) == (None, "mira")
    assert len(mira.get("/me/sessions").json()) == 1


def test_nobody_ends_or_sees_somebody_elses_session(mira, browser):
    ivo = join(mira, browser)
    his = ivo.get("/me/sessions").json()
    assert len(his) == 1
    assert mira.delete(f"/me/sessions/{his[0]['id']}").status_code == 204

    assert who(ivo) == "ivo"


def test_a_session_too_old_to_use_isnt_listed(mira, elsewhere, clock):
    clock.pass_by(hours=7)
    mira.get("/session")
    clock.pass_by(hours=6)

    assert len(mira.get("/me/sessions").json()) == 1
