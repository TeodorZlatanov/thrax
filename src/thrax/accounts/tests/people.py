"""People for the tests of what an Account manager does: Mira, who manages, and who she invites."""

from collections.abc import Callable

from fastapi.testclient import TestClient

from thrax.accounts.tests.test_signing_in import FIRST

IVO = {"name": "Ivo", "username": "ivo", "password": "over the south pole"}


def look(client: TestClient, token: str) -> int:
    """Open a link without using it, and return the answer's status."""
    return client.post("/links/look", json={"token": token}).status_code


def access(*held: str) -> dict[str, bool]:
    """Spell out an access: any of "operator", "instructor" and "manager"."""
    return {
        "is_operator": "operator" in held,
        "is_instructor": "instructor" in held,
        "manages_accounts": "manager" in held,
    }


def invite(manager: TestClient, *held: str) -> str:
    """Make an invitation, and return its token."""
    made = manager.post("/invitations", json=access(*held))
    assert made.status_code == 201
    return made.json()["token"]


def join(
    manager: TestClient, browser: Callable[..., TestClient], *held: str, **changed: str
) -> TestClient:
    """Invite Ivo, or whoever `changed` makes him, and return his browser once he has joined."""
    client = browser()
    joined = client.post("/links/join", json={**IVO, **changed, "token": invite(manager, *held)})
    assert joined.status_code == 201
    return client


def first_account(client: TestClient) -> TestClient:
    """Make Mira's account, the first, which manages the others."""
    client.post("/first-account", json=FIRST)
    return client


def person(manager: TestClient, username: str) -> dict:
    """Return someone as the Accounts screen lists them."""
    return next(each for each in manager.get("/people").json() if each["username"] == username)


def change(manager: TestClient, username: str, *becomes: str) -> int:
    """Give someone other access, as the screen does, and return the answer's status."""
    who = person(manager, username)
    chosen = {"was": who["access"], "becomes": access(*becomes)}
    return manager.put(f"/people/{who['id']}/access", json=chosen).status_code


def act(manager: TestClient, who: str, action: str, **body: str) -> int:
    """Deactivate, reactivate or erase someone, and return the answer's status."""
    address = f"/people/{person(manager, who)['id']}/{action}"
    return manager.post(address, json=body or None).status_code


def changes(manager: TestClient) -> list[tuple[str | None, str, str | None]]:
    """Return the account changes, oldest first: by whom, what, and to whom."""
    return [
        (
            each["by"] and each["by"]["name"],
            each["kind"],
            each["account"] and each["account"]["name"],
        )
        for each in reversed(manager.get("/changes").json())
    ]
