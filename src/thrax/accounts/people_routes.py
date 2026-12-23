"""The HTTP endpoints of the Accounts screen, for Account managers alone."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from thrax.accounts.accounts import Access, NoSuchAccount, NotAnAccountManager, plain_username
from thrax.accounts.fields import Typed
from thrax.accounts.invitations import Invitation, Invitations
from thrax.accounts.password_links import NewLink, PasswordLinks
from thrax.accounts.people import (
    OWN_ACCOUNT,
    AccountChange,
    ChangeRefused,
    NoSuchPerson,
    People,
    Person,
)
from thrax.accounts.sessions import SignedIn
from thrax.accounts.sign_in_tries import SignInTries

NOT_A_MANAGER = "This screen is for Account managers."


class NewAccess(BaseModel):
    """The access to give someone, and what they held when it was chosen."""

    was: Access
    becomes: Access


class Erasing(BaseModel):
    """The username of the account to erase, typed again."""

    username: Typed


@contextmanager
def _refusals() -> Generator[None]:
    """Answer a refused change with its reason."""
    try:
        yield
    except NotAnAccountManager:
        raise HTTPException(403, NOT_A_MANAGER) from None
    except NoSuchPerson, NoSuchAccount:
        raise HTTPException(404, "There is no such account any more.") from None
    except ChangeRefused as refused:
        raise HTTPException(409, str(refused)) from None


def people_routes(
    *,
    people: People,
    invitations: Invitations,
    links: PasswordLinks,
    tries: SignInTries,
    signed_in: Callable[..., SignedIn],
    now: Callable[[], datetime],
) -> APIRouter:
    """Build the endpoints; each one asks `signed_in` who it is, and refuses all but a manager."""

    def manager(me: Annotated[SignedIn, Depends(signed_in)]) -> UUID:
        if not me.account.manages_accounts:
            raise HTTPException(403, NOT_A_MANAGER)
        return me.account.id

    router = APIRouter(dependencies=[Depends(manager)])
    type Manager = Annotated[UUID, Depends(manager)]

    @router.get("/people")
    def read_people() -> list[Person]:
        """List everyone with an account."""
        return people.all()

    @router.get("/changes")
    def read_changes(before: int | None = None) -> list[AccountChange]:
        """List the account changes, newest first, a page at a time."""
        return people.changes(before)

    @router.put("/people/{person}/access", status_code=204)
    def change_access(person: UUID, chosen: NewAccess, by: Manager) -> None:
        """Change someone's roles, from their next request on."""
        with _refusals():
            people.set_access(by, person, chosen.was, chosen.becomes, now())

    @router.post("/people/{person}/deactivate", status_code=204)
    def deactivate(person: UUID, by: Manager) -> None:
        """Shut someone out at once."""
        with _refusals():
            people.deactivate(by, person, now())

    @router.post("/people/{person}/reactivate", status_code=204)
    def reactivate(person: UUID, by: Manager) -> None:
        """Let someone deactivated back in."""
        with _refusals():
            people.reactivate(by, person, now())

    @router.post("/people/{person}/erase", status_code=204)
    def erase(person: UUID, typed: Erasing, by: Manager) -> None:
        """Forget who a deactivated account was, for good."""
        username = plain_username(typed.username)
        with _refusals():
            people.erase(by, person, username, now())
        tries.forget(username)

    @router.post("/people/{person}/password-link", status_code=201)
    def make_password_link(person: UUID, by: Manager) -> NewLink:
        """Make the link with which someone chooses a new password. It is never shown again."""
        # Theirs would change the password without the current one, which their own screen asks for.
        if person == by:
            raise HTTPException(409, OWN_ACCOUNT)
        with _refusals():
            return links.make_for(person, by, now())

    @router.get("/invitations")
    def read_invitations() -> list[Invitation]:
        """List the invitations still waiting, without their links."""
        return invitations.waiting(now())

    @router.post("/invitations", status_code=201)
    def invite(access: Access, by: Manager) -> NewLink:
        """Make an invitation to an account with `access`. Its link is never shown again."""
        with _refusals():
            return invitations.make(by, access, now())

    @router.delete("/invitations/{invitation}", status_code=204)
    def cancel_invitation(invitation: UUID, by: Manager) -> None:
        """Stop an invitation's link from working."""
        with _refusals():
            invitations.cancel(by, invitation, now())

    return router
