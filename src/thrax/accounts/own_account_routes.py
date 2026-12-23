"""The HTTP endpoints of the Your account screen, for everyone signed in, about themselves."""

from collections.abc import Callable
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from thrax.accounts.accounts import Account
from thrax.accounts.fields import Typed, checked_name, checked_new_password, refuse_field
from thrax.accounts.own_account import OpenSession, OwnAccount
from thrax.accounts.passwords import Passwords
from thrax.accounts.sessions import SignedIn


class NewName(BaseModel):
    """A name, as typed."""

    name: Typed


class PasswordChange(BaseModel):
    """The password someone has, and the one they want."""

    current: Typed
    password: Typed


def own_account_routes(
    *,
    own: OwnAccount,
    passwords: Passwords,
    signed_in: Callable[..., SignedIn],
    with_password: Callable[[str, str, datetime], Account | None],
    now: Callable[[], datetime],
) -> APIRouter:
    """Build the endpoints; each one asks `signed_in` who it is.

    `with_password` checks a username's password and counts the try.
    """
    router = APIRouter(prefix="/me")
    type Me = Annotated[SignedIn, Depends(signed_in)]

    @router.put("/name", status_code=204)
    def rename(typed: NewName, me: Me) -> None:
        """Change my name."""
        name = checked_name(typed.name)
        if name != me.account.name:
            own.rename(me, name, now())

    @router.put(
        "/password",
        status_code=204,
        responses={
            422: {"description": "A field won't do"},
            429: {"description": "Too many tries"},
        },
    )
    def change_password(typed: PasswordChange, me: Me) -> None:
        """Change my password, and sign me out everywhere else."""
        at = now()
        # First, so a new password that won't do doesn't cost a try.
        checked_new_password(typed.password, me.account.username)
        if with_password(me.account.username, typed.current, at) is None:
            refuse_field("current", "That isn't your current password.")
        own.change_password(me, passwords.hash(typed.password), at)

    @router.get("/sessions")
    def read_sessions(me: Me) -> list[OpenSession]:
        """List where I am signed in."""
        return own.sessions(me, now())

    @router.delete("/sessions", status_code=204)
    def end_other_sessions(me: Me) -> None:
        """Sign me out everywhere but here."""
        own.end_other_sessions(me, now())

    @router.delete("/sessions/{session}", status_code=204)
    def end_session(session: UUID, me: Me) -> None:
        """Sign me out in one place."""
        own.end_session(me, session, now())

    return router
