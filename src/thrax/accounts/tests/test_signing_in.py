"""Signing in: the first account, sessions, and what a wrong password may not give away."""

import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from thrax.accounts.accounts import username_problem
from thrax.accounts.passwords import password_problem
from thrax.accounts.sessions import browser_name

PASSWORD = "a quiet night over Plana"
FIRST = {"name": "Mira", "username": "mira", "password": PASSWORD}
MIRA = {"username": "mira", "password": PASSWORD}


def who(client) -> str | None:
    account = client.get("/session").json()["account"]
    return account and account["username"]


def test_with_no_account_the_page_asks_for_the_first_and_signs_it_in(browser):
    with browser() as client:
        before = client.get("/session").json()
        made = client.post("/first-account", json=FIRST)

        assert before == {"account": None, "first_account_needed": True}
        assert made.status_code == 201
        assert who(client) == "mira"


def test_the_first_account_is_made_once_and_never_again(browser):
    with browser() as mine:
        mine.post("/first-account", json=FIRST)
        other = browser()
        again = other.post("/first-account", json={**FIRST, "username": "ivo"})

        assert again.status_code == 409
        assert other.get("/session").json() == {"account": None, "first_account_needed": False}


def test_two_browsers_making_the_first_account_at_once_make_one(browser):
    with browser() as client, ThreadPoolExecutor(4) as threads:
        answers = threads.map(
            lambda name: client.post("/first-account", json={**FIRST, "username": name}),
            ["ada", "ben", "cleo", "dan"],
        )
        assert sorted(answer.status_code for answer in answers) == [201, 409, 409, 409]


@pytest.mark.parametrize(
    ("changed", "field"),
    [
        ({"name": "  "}, "name"),
        ({"username": "m"}, "username"),
        ({"username": "mira nova"}, "username"),
        ({"password": "short"}, "password"),
        ({"password": "MIRA-over-Plana"}, "password"),
        ({"password": "thrax-over-Plana"}, "password"),
    ],
)
def test_a_first_account_with_a_bad_field_is_refused_by_that_field(browser, changed, field):
    with browser() as client:
        answer = client.post("/first-account", json={**FIRST, **changed})

        assert answer.status_code == 422
        assert answer.json()["detail"]["field"] == field
        assert client.get("/session").json()["first_account_needed"]


def test_signing_in_takes_the_username_in_any_case_and_out_ends_the_session(browser):
    with browser() as first:
        first.post("/first-account", json=FIRST)
        other = browser()
        assert other.post("/session", json={**MIRA, "username": " Mira "}).status_code == 200
        kept = other.cookies["thrax_session"]

        assert other.delete("/session").status_code == 204
        other.cookies.set("thrax_session", kept)

        assert who(other) is None
        assert who(first) == "mira"


def test_the_cookie_cant_be_read_by_scripts_or_sent_from_another_site(browser):
    with browser() as client:
        cookie = client.post("/first-account", json=FIRST).headers["set-cookie"]

    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Path=/" in cookie


def test_a_wrong_username_and_a_wrong_password_answer_the_same(browser):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        other = browser()
        wrong_password = other.post("/session", json={**MIRA, "password": "not this one"})
        wrong_username = other.post("/session", json={**MIRA, "username": "ivo"})

    assert wrong_password.status_code == wrong_username.status_code == 401
    assert wrong_password.json() == wrong_username.json()


@pytest.mark.parametrize("username", ["mira", "nobody"])
def test_the_eleventh_try_in_15_minutes_waits_whoever_it_is_for(browser, clock, username):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        other = browser()
        typed = {"username": username, "password": "a guess"}
        tries = []
        for _ in range(10):
            tries.append(other.post("/session", json=typed).status_code)
            clock.pass_by(seconds=30)
        refused = other.post("/session", json={"username": username, "password": PASSWORD})
        clock.pass_by(seconds=int(refused.headers["retry-after"]) + 1)
        later = other.post("/session", json=typed)

    assert tries == [401] * 10
    assert refused.status_code == 429
    # The first try was 5 minutes ago, so its place comes free in 10.
    assert refused.headers["retry-after"] == "600"
    assert later.status_code == 401


def test_tries_sent_together_are_all_counted(browser):
    with browser() as client, ThreadPoolExecutor(8) as threads:
        client.post("/first-account", json=FIRST)
        typed = {"username": "mira", "password": "a guess"}
        answers = list(threads.map(lambda _: client.post("/session", json=typed), range(20)))

    assert sorted(answer.status_code for answer in answers) == [401] * 10 + [429] * 10


def test_the_right_password_forgets_the_tries_before_it(browser):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        for _ in range(3):
            for _ in range(9):
                client.post("/session", json={**MIRA, "password": "a guess"})
            assert client.post("/session", json=MIRA).status_code == 200


def test_a_session_lasts_7_days_while_it_is_used(browser, clock):
    with browser() as client:
        client.post("/first-account", json=FIRST)
        for _ in range(15):
            clock.pass_by(hours=11)
            used = who(client)
        # Used 4 hours ago, and begun an hour more than 7 days ago.
        clock.pass_by(hours=4)

        assert used == "mira"
        assert who(client) is None


def test_a_session_ends_after_12_hours_unused(browser, clock):
    with browser() as client:
        token = client.post("/first-account", json=FIRST).cookies["thrax_session"]
        clock.pass_by(hours=12, seconds=1)

        assert client.get("/session", headers={"Cookie": f"thrax_session={token}"}).json() == {
            "account": None,
            "first_account_needed": False,
        }


def test_a_change_asked_for_by_another_site_is_refused(browser):
    with browser() as client:
        for origin in ("http://localhost:3000", "https://example.com", "null"):
            answer = client.post("/first-account", json=FIRST, headers={"Origin": origin})
            assert answer.status_code == 403
        del client.headers["Origin"]
        assert client.post("/first-account", json=FIRST).status_code == 403
        assert client.get("/session").json()["first_account_needed"]


def test_the_database_keeps_no_password_no_token_and_no_typed_username(browser, database_url):
    with browser() as client:
        token = client.post("/first-account", json=FIRST).cookies["thrax_session"]
        client.post("/session", json={"username": "my-password-by-mistake", "password": "x"})
        with psycopg.connect(database_url) as connection:
            rows = [
                str(row)
                for table in ("account", "session", "sign_in_try", "account_change")
                for row in connection.execute(f"SELECT * FROM {table}").fetchall()
            ]

    everything = "\n".join(rows)
    assert "$argon2id$" in everything
    for secret in (PASSWORD, token, "my-password-by-mistake"):
        assert secret not in everything


def test_an_account_change_is_never_changed_or_deleted(browser, database_url):
    with browser() as client:
        client.post("/first-account", json=FIRST)
    for statement in ("UPDATE account_change SET kind = 'x'", "DELETE FROM account_change"):
        with (
            psycopg.connect(database_url) as connection,
            pytest.raises(psycopg.errors.RaiseException),
        ):
            connection.execute(statement)


def test_a_session_survives_a_restart_and_is_deleted_30_days_after_its_end(
    start_service, clock, database_url
):
    with start_service()() as client:
        token = client.post("/first-account", json=FIRST).cookies["thrax_session"]
    with start_service()() as client:
        client.cookies.set("thrax_session", token)
        assert who(client) == "mira"
    clock.pass_by(days=31)
    with start_service()(), psycopg.connect(database_url, autocommit=True) as connection:
        deadline = time.monotonic() + 10
        while connection.execute("SELECT 1 FROM session").fetchone() is not None:
            assert time.monotonic() < deadline, "The session is still kept"
            time.sleep(0.01)


@pytest.mark.parametrize(
    ("user_agent", "name"),
    [
        (
            "Mozilla/5.0 (X11; Linux x86_64; rv:145.0) Gecko/20100101 Firefox/145.0",
            "Firefox on Linux",
        ),
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/143.0.0.0 Safari/537.36 Edg/143.0.0.0",
            "Edge on Windows",
        ),
        (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/18.1 Safari/605.1.15",
            "Safari on macOS",
        ),
        ("", "Unknown browser"),
    ],
)
def test_a_browser_is_kept_by_name_and_system_only(user_agent, name):
    assert browser_name(user_agent) == name


def test_what_a_username_and_a_password_may_be():
    assert username_problem("m.nova-2") is None
    assert username_problem("-mira") is not None
    assert username_problem("x" * 33) is not None
    assert password_problem("тиха нощ над Плана", "mira") is None
    assert password_problem("x" * 129, "mira") == "Use at most 128 characters."
