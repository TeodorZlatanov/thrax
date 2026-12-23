"""Password links: made on the computer running Thrax, and good for one new password."""

import pytest

from thrax.accounts import make_password_link
from thrax.accounts.tests.test_signing_in import FIRST, MIRA, who

NEW = "a second quiet night"


@pytest.fixture
def make_link(database_url, monkeypatch, capsys, clock):
    """Run `./manage.py password-link`, and return its exit status and what it printed."""
    monkeypatch.setenv("THRAX_ACCOUNTS_DATABASE_URL", database_url)

    class AtTheClock(make_password_link.datetime):
        @classmethod
        def now(cls, tz=None):
            return clock()

    monkeypatch.setattr(make_password_link, "datetime", AtTheClock)

    def run(username: str = "mira") -> tuple[int, str]:
        status = make_password_link.main([username])
        printed = capsys.readouterr()
        return status, printed.out + printed.err

    return run


def token_of(printed: str) -> str:
    return printed.strip().rpartition("/link#")[2]


def test_a_link_changes_the_password_once_and_signs_out_everywhere_else(browser, make_link):
    with browser() as first:
        first.post("/first-account", json=FIRST)
        status, printed = make_link("Mira")
        token = token_of(printed)
        other = browser()
        looked = other.post("/links/look", json={"token": token})
        used = other.post("/links/password", json={"token": token, "password": NEW})
        again = other.post("/links/password", json={"token": token, "password": NEW})

        assert status == 0
        assert looked.json() == {"kind": "password", "username": "mira"}
        assert used.status_code == 200
        assert (who(other), who(first)) == ("mira", None)
        assert again.status_code == 410
        assert first.post("/session", json=MIRA).status_code == 401
        assert first.post("/session", json={**MIRA, "password": NEW}).status_code == 200


def test_a_refused_password_leaves_the_link_working(browser, make_link):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        token = token_of(make_link()[1])
        refused = client.post(
            "/links/password", json={"token": token, "password": "mira's own one"}
        )

        assert refused.status_code == 422
        assert refused.json()["detail"]["field"] == "password"
        assert who(client) == "mira"
        assert client.post("/links/look", json={"token": token}).status_code == 200


def test_a_newer_link_or_7_days_ends_a_link(browser, make_link, clock):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        replaced = token_of(make_link()[1])
        newest = token_of(make_link()[1])
        assert client.post("/links/look", json={"token": replaced}).status_code == 410
        assert client.post("/links/look", json={"token": newest}).status_code == 200
        clock.pass_by(days=7)
        assert client.post("/links/look", json={"token": newest}).status_code == 410


def test_a_new_password_ends_a_lock(browser, make_link):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        other = browser()
        for _ in range(11):
            locked = other.post("/session", json={**MIRA, "password": "a guess"})
        token = token_of(make_link()[1])
        other.post("/links/password", json={"token": token, "password": NEW})

        assert locked.status_code == 429
        assert other.post("/session", json={**MIRA, "password": NEW}).status_code == 200


def test_no_link_is_made_for_a_username_nobody_has(browser, make_link):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        assert make_link("ivo") == (1, "No active account has the username ivo.\n")
