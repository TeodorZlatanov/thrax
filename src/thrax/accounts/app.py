"""The accounts service: who may use Thrax, who is signed in, and the gate every request passes."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.accounts.accounts import (
    Access,
    Account,
    Accounts,
    FirstAccountExists,
    Someone,
    plain_username,
    write_change,
)
from thrax.accounts.fields import Typed, checked_new_account, refuse_field
from thrax.accounts.gate import from_elsewhere
from thrax.accounts.invitations import Invitations, UsernameTaken
from thrax.accounts.own_account import OwnAccount
from thrax.accounts.own_account_routes import own_account_routes
from thrax.accounts.password_links import LinkEnded, PasswordLinks, PasswordRefused
from thrax.accounts.passwords import Passwords, password_problem
from thrax.accounts.people import People
from thrax.accounts.people_routes import people_routes
from thrax.accounts.rules import READING, Role, refusal
from thrax.accounts.sessions import LASTS, Sessions, SignedIn, acting_role, browser_name
from thrax.accounts.sign_in_tries import AT_MOST, SignInTries
from thrax.postgres import create_missing_database, upgrade_schema

COOKIE = "thrax_session"
MIGRATIONS = Path(__file__).parent / "migrations"
FORGET_EVERY_S = 3600.0
FROM_ELSEWHERE = "This didn't come from Thrax's own page."
WRONG = "Wrong username or password."
SIGN_IN_FIRST = "Sign in to Thrax first."
LINK_ENDED = "This link no longer works."

logger = logging.getLogger(__name__)

type SessionCookie = Annotated[str | None, Cookie(alias=COOKIE)]
type Origin = Annotated[str | None, Header()]
type UserAgent = Annotated[str, Header()]


class SignedInAccount(BaseModel):
    """The account a browser is signed in to."""

    id: str
    name: str
    username: str
    roles: list[Role]
    """Those it holds beside Viewer, which everyone is."""
    acting_as: Role
    manages_accounts: bool


class SessionState(BaseModel):
    """What the page needs before it shows anything: who is signed in, if anyone."""

    account: SignedInAccount | None
    first_account_needed: bool = False


class Credentials(BaseModel):
    """A username and its password, as typed."""

    username: Typed
    password: Typed


class NewAccount(Credentials):
    """The first account, as typed."""

    name: Typed


class ActingAs(BaseModel):
    """The role to act as."""

    role: Role


class LinkToken(BaseModel):
    """The secret at the end of a link."""

    token: Typed


class NewPassword(LinkToken):
    """A new password, for the account a link belongs to."""

    password: Typed


class Joining(LinkToken, NewAccount):
    """The account somebody invited makes, as typed."""


class PasswordLinkFound(BaseModel):
    """Whose password a link changes."""

    kind: Literal["password"] = "password"
    username: str


class InvitationFound(BaseModel):
    """What a link invites its holder to."""

    kind: Literal["invitation"] = "invitation"
    invited_by: str | None
    """None once whoever made it was erased."""
    access: Access


def _state(account: Account, role: Role) -> SessionState:
    return SessionState(
        account=SignedInAccount(
            id=str(account.id),
            name=account.name,
            username=account.username,
            roles=account.roles,
            acting_as=role,
            manages_accounts=account.manages_accounts,
        )
    )


def _new_session(account: Account) -> SessionState:
    """The state of a session just started, which acts as the first role its account holds."""
    return _state(account, acting_role(account, None))


def create_app(
    *,
    database_url: str,
    own_addresses: frozenset[str],
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    passwords: Passwords | None = None,
    forget_every_s: float = FORGET_EVERY_S,
) -> FastAPI:
    """Build the accounts service on the PostgreSQL at `database_url`, creating it if missing.

    `own_addresses` are the origins Thrax's page is served from; a change asked for from any other
    is refused. Every `forget_every_s` it deletes the sessions, links and tries kept long enough.
    """
    pool = ConnectionPool(database_url, open=False)
    accounts = Accounts(pool)
    sessions = Sessions(pool)
    links = PasswordLinks(pool)
    invitations = Invitations(pool)
    tries = SignInTries(pool)
    checker = passwords or Passwords()

    def forget_old() -> None:
        at = now()
        for kept in (sessions, links, tries):
            kept.forget_old(at)

    async def keep_forgetting() -> None:
        while True:
            try:
                await asyncio.to_thread(forget_old)
            except Exception:
                logger.exception("Old sessions can't be deleted; tried again later")
            await asyncio.sleep(forget_every_s)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        await asyncio.to_thread(create_missing_database, database_url)
        await asyncio.to_thread(upgrade_schema, database_url, MIGRATIONS)
        await asyncio.to_thread(pool.open)
        forgetting = asyncio.create_task(keep_forgetting())
        yield
        forgetting.cancel()
        with suppress(asyncio.CancelledError):
            await forgetting
        await asyncio.to_thread(pool.close)

    # No page of its own endpoints: this service answers people who aren't signed in.
    app = FastAPI(title="Thrax accounts", lifespan=lifespan, openapi_url=None)

    def own_page(request: Request, origin: Origin = None) -> None:
        """Refuse a change another site asks for."""
        if from_elsewhere(request.method, origin, own_addresses):
            raise HTTPException(403, FROM_ELSEWHERE)

    from_own_page = [Depends(own_page)]

    def signed_in_here(thrax_session: SessionCookie = None) -> SignedIn:
        """Say whose session a request is in, and refuse one in none."""
        signed_in = sessions.signed_in(thrax_session, now())
        if signed_in is None:
            raise HTTPException(401, SIGN_IN_FIRST)
        return signed_in

    def with_password(username: str, password: str, at: datetime) -> Account | None:
        """Return the active account these belong to; None when they don't, which costs a try."""
        tried = tries.take(username, at)
        if isinstance(tried, datetime):
            wait_s = max(1, round((tried - at).total_seconds()))
            raise HTTPException(429, "Too many tries.", headers={"Retry-After": str(wait_s)})
        found = accounts.with_password(username)
        if not checker.matches(password, None if found is None else found[1]):
            if found is not None and tried == AT_MOST:
                with pool.connection() as connection:
                    write_change(connection, at, "locked", found[0].id, None)
            return None
        assert found is not None
        tries.forget(username)
        return found[0]

    def give_cookie(response: Response, token: str) -> None:
        response.set_cookie(
            COOKIE,
            token,
            max_age=int(LASTS.total_seconds()),
            path="/",
            httponly=True,
            samesite="strict",
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report that the service is up."""
        return {"status": "ok"}

    @app.get("/check", status_code=204)
    def check(
        x_forwarded_method: Annotated[str, Header()] = "GET",
        x_forwarded_uri: Annotated[str, Header()] = "/",
        origin: Origin = None,
        accept: Annotated[str, Header()] = "",
        thrax_session: SessionCookie = None,
    ) -> Response:
        """Answer the proxy, which asks before it passes a request on to any other service.

        204 lets it through, with the account and its role in headers for the service. Anything
        else goes back to the browser instead: someone opening a page signed out is sent to sign in.
        """
        if from_elsewhere(x_forwarded_method, origin, own_addresses):
            raise HTTPException(403, FROM_ELSEWHERE)
        signed_in = sessions.signed_in(thrax_session, now())
        if signed_in is None:
            if x_forwarded_method in READING and "text/html" in accept:
                return RedirectResponse(f"/?then={quote(x_forwarded_uri, safe='')}", 303)
            raise HTTPException(401, SIGN_IN_FIRST)
        if refused := refusal(signed_in.role, x_forwarded_method, x_forwarded_uri):
            raise HTTPException(403, {"problem": refused.problem, "needs": refused.needs})
        return Response(
            status_code=204,
            headers={
                "X-Thrax-Account": str(signed_in.account.id),
                "X-Thrax-Role": signed_in.role,
            },
        )

    @app.get("/session")
    def read_session(thrax_session: SessionCookie = None) -> SessionState:
        """Say who this browser is signed in as, or whether the first account is still to make."""
        signed_in = sessions.signed_in(thrax_session, now())
        if signed_in is not None:
            return _state(signed_in.account, signed_in.role)
        return SessionState(account=None, first_account_needed=not accounts.any())

    @app.get("/names", dependencies=[Depends(signed_in_here)])
    def read_names() -> list[Someone]:
        """Return the names the records are shown with, for everyone signed in."""
        return accounts.names()

    @app.post(
        "/session",
        dependencies=from_own_page,
        responses={
            401: {"description": "Wrong username or password"},
            429: {"description": "Too many tries"},
        },
    )
    def sign_in(
        typed: Credentials,
        response: Response,
        user_agent: UserAgent = "",
        thrax_session: SessionCookie = None,
    ) -> SessionState:
        """Start a session. The answer never tells a wrong username from a wrong password."""
        at = now()
        account = with_password(plain_username(typed.username), typed.password, at)
        if account is None:
            raise HTTPException(401, WRONG)
        if thrax_session:
            sessions.end(thrax_session, at)
        give_cookie(response, sessions.start(account.id, browser_name(user_agent), at))
        return _new_session(account)

    @app.put(
        "/session/role",
        dependencies=from_own_page,
        responses={401: {"description": "No session"}, 403: {"description": "Not held"}},
    )
    def act_as(chosen: ActingAs, thrax_session: SessionCookie = None) -> SessionState:
        """Act as another role the account holds, in every window of this browser."""
        signed_in = sessions.signed_in(thrax_session, now())
        if signed_in is None or thrax_session is None:
            raise HTTPException(401, SIGN_IN_FIRST)
        if chosen.role not in signed_in.account.roles:
            raise HTTPException(403, f"This account isn't an {chosen.role.capitalize()}.")
        sessions.act_as(thrax_session, chosen.role)
        return _state(signed_in.account, chosen.role)

    @app.delete("/session", status_code=204, dependencies=from_own_page)
    def sign_out(response: Response, thrax_session: SessionCookie = None) -> None:
        """End this browser's session."""
        if thrax_session:
            sessions.end(thrax_session, now())
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")

    @app.post(
        "/first-account",
        status_code=201,
        dependencies=from_own_page,
        responses={409: {"description": "There is an account already"}},
    )
    def create_first_account(
        typed: NewAccount, response: Response, user_agent: UserAgent = ""
    ) -> SessionState:
        """Make the first account, with every role, and sign it in. It works once, ever."""
        if accounts.any():
            raise HTTPException(409, "The first account exists now.")
        name, username = checked_new_account(typed.name, typed.username, typed.password)
        at = now()
        try:
            account = accounts.create_first(name, username, checker.hash(typed.password), at)
        except FirstAccountExists:
            raise HTTPException(409, "The first account exists now.") from None
        give_cookie(response, sessions.start(account.id, browser_name(user_agent), at))
        return _new_session(account)

    @app.post(
        "/links/look",
        dependencies=from_own_page,
        responses={410: {"description": "The link no longer works"}},
    )
    def look_at_link(held: LinkToken) -> PasswordLinkFound | InvitationFound:
        """Say what a link is for, without using it."""
        at = now()
        with suppress(LinkEnded):
            return PasswordLinkFound(username=links.account_of(held.token, at).username)
        try:
            invited_by, access = invitations.look(held.token, at)
        except LinkEnded:
            raise HTTPException(410, LINK_ENDED) from None
        return InvitationFound(invited_by=invited_by, access=access)

    @app.post(
        "/links/join",
        status_code=201,
        dependencies=from_own_page,
        responses={410: {"description": "The link no longer works"}},
    )
    def join(
        typed: Joining,
        response: Response,
        user_agent: UserAgent = "",
        thrax_session: SessionCookie = None,
    ) -> SessionState:
        """Make the account an invitation is for, and sign this browser in to it."""
        name, username = checked_new_account(typed.name, typed.username, typed.password)
        at = now()
        try:
            account, token = invitations.use(
                typed.token,
                name,
                username,
                lambda: checker.hash(typed.password),
                browser_name(user_agent),
                at,
            )
        except LinkEnded:
            raise HTTPException(410, LINK_ENDED) from None
        except UsernameTaken:
            refuse_field("username", "That username is taken.")
        if thrax_session:
            sessions.end(thrax_session, at)
        give_cookie(response, token)
        return _new_session(account)

    @app.post(
        "/links/password",
        dependencies=from_own_page,
        responses={410: {"description": "The link no longer works"}},
    )
    def choose_password(
        chosen: NewPassword, response: Response, user_agent: UserAgent = ""
    ) -> SessionState:
        """Change the password of a link's account, end its sessions, and sign this browser in."""

        def hash_for(account: Account) -> str:
            if problem := password_problem(chosen.password, account.username):
                raise PasswordRefused(problem)
            return checker.hash(chosen.password)

        try:
            account, token = links.use(chosen.token, hash_for, browser_name(user_agent), now())
        except LinkEnded:
            raise HTTPException(410, LINK_ENDED) from None
        except PasswordRefused as refused:
            refuse_field("password", str(refused))
        tries.forget(account.username)
        give_cookie(response, token)
        return _new_session(account)

    app.include_router(
        own_account_routes(
            own=OwnAccount(pool),
            passwords=checker,
            signed_in=signed_in_here,
            with_password=with_password,
            now=now,
        ),
        dependencies=from_own_page,
    )
    app.include_router(
        people_routes(
            people=People(pool),
            invitations=invitations,
            links=links,
            tries=tries,
            signed_in=signed_in_here,
            now=now,
        ),
        dependencies=from_own_page,
    )
    return app


app = create_app(
    database_url=os.environ.get("THRAX_ACCOUNTS_DATABASE_URL", ""),
    own_addresses=frozenset(
        os.environ.get("THRAX_ADDRESSES", "http://localhost:8080 http://127.0.0.1:8080").split()
    ),
)
