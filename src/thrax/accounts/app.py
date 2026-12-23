"""The accounts service: who may use Thrax, who is signed in, and the gate every request passes."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, NoReturn
from urllib.parse import quote

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Response
from fastapi.responses import RedirectResponse
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

from thrax.accounts.accounts import (
    Account,
    Accounts,
    FirstAccountExists,
    plain_username,
    username_problem,
    write_change,
)
from thrax.accounts.gate import from_elsewhere
from thrax.accounts.password_links import LinkEnded, PasswordLinks, PasswordRefused
from thrax.accounts.passwords import Passwords, password_problem
from thrax.accounts.rules import READING, Role, refusal
from thrax.accounts.sessions import LASTS, Sessions, SignedIn, acting_role, browser_name
from thrax.accounts.sign_in_tries import AT_MOST, SignInTries
from thrax.postgres import create_missing_database, upgrade_schema

COOKIE = "thrax_session"
MIGRATIONS = Path(__file__).parent / "migrations"
FORGET_EVERY_S = 3600.0
FROM_ELSEWHERE = "This didn't come from Thrax's own page."
WRONG = "Wrong username or password."

logger = logging.getLogger(__name__)

type Typed = Annotated[str, Field(max_length=1000)]
"""What someone typed into a field, bounded before anything is done with it."""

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


class LinkedAccount(BaseModel):
    """Whose password a link changes."""

    username: str


def _state(signed_in: SignedIn) -> SessionState:
    account = signed_in.account
    return SessionState(
        account=SignedInAccount(
            id=str(account.id),
            name=account.name,
            username=account.username,
            roles=account.roles,
            acting_as=signed_in.role,
        )
    )


def _new_session(account: Account) -> SessionState:
    """The state of a session just started, which acts as the first role its account holds."""
    return _state(SignedIn(account, acting_role(account, None)))


def _refuse_field(field: str, problem: str) -> NoReturn:
    raise HTTPException(422, {"field": field, "problem": problem})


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

    def own_page(origin: Origin = None) -> None:
        """Refuse a change another site asks for."""
        if from_elsewhere("POST", origin, own_addresses):
            raise HTTPException(403, FROM_ELSEWHERE)

    from_own_page = [Depends(own_page)]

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
            raise HTTPException(401, "Sign in to Thrax first.")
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
            return _state(signed_in)
        return SessionState(account=None, first_account_needed=not accounts.any())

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
        username = plain_username(typed.username)
        tried = tries.take(username, at)
        if isinstance(tried, datetime):
            wait_s = max(1, round((tried - at).total_seconds()))
            raise HTTPException(429, "Too many tries.", headers={"Retry-After": str(wait_s)})
        found = accounts.with_password(username)
        if not checker.matches(typed.password, None if found is None else found[1]):
            if found is not None and tried == AT_MOST:
                with pool.connection() as connection:
                    write_change(connection, at, "locked", found[0].id, None)
            raise HTTPException(401, WRONG)
        assert found is not None
        tries.forget(username)
        if thrax_session:
            sessions.end(thrax_session, at)
        give_cookie(response, sessions.start(found[0].id, browser_name(user_agent), at))
        return _new_session(found[0])

    @app.put(
        "/session/role",
        dependencies=from_own_page,
        responses={401: {"description": "No session"}, 403: {"description": "Not held"}},
    )
    def act_as(chosen: ActingAs, thrax_session: SessionCookie = None) -> SessionState:
        """Act as another role the account holds, in every window of this browser."""
        signed_in = sessions.signed_in(thrax_session, now())
        if signed_in is None or thrax_session is None:
            raise HTTPException(401, "Sign in to Thrax first.")
        if chosen.role not in signed_in.account.roles:
            raise HTTPException(403, f"This account isn't an {chosen.role.capitalize()}.")
        sessions.act_as(thrax_session, chosen.role)
        return _state(SignedIn(signed_in.account, chosen.role))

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
        name, username = typed.name.strip(), plain_username(typed.username)
        if not name:
            _refuse_field("name", "Enter your name.")
        if len(name) > 80:
            _refuse_field("name", "Use at most 80 characters.")
        if problem := username_problem(username):
            _refuse_field("username", problem)
        if problem := password_problem(typed.password, username):
            _refuse_field("password", problem)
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
    def look_at_link(held: LinkToken) -> LinkedAccount:
        """Say whose password a link changes, without using it."""
        try:
            return LinkedAccount(username=links.account_of(held.token, now()).username)
        except LinkEnded:
            raise HTTPException(410, "This link no longer works.") from None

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
            raise HTTPException(410, "This link no longer works.") from None
        except PasswordRefused as refused:
            _refuse_field("password", str(refused))
        tries.forget(account.username)
        give_cookie(response, token)
        return _new_session(account)

    return app


app = create_app(
    database_url=os.environ.get("THRAX_ACCOUNTS_DATABASE_URL", ""),
    own_addresses=frozenset(
        os.environ.get("THRAX_ADDRESSES", "http://localhost:8080 http://127.0.0.1:8080").split()
    ),
)
