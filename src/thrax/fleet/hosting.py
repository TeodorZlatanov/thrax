"""One service process hosting an app for each flying spacecraft, at `/<catalogue number>/`.

A service's app for one spacecraft doesn't know about the others. This starts one for each, stops
it when its spacecraft is retired, and starts a new one without touching those already running.
"""

import asyncio
import logging
from collections.abc import AsyncGenerator, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from fastapi import FastAPI
from starlette.routing import Mount

from thrax.fleet.registry import Fleet, FleetSpacecraft, flying

CHECK_EVERY_S = 1.0
RETRY_AFTER_S = 10.0
START_AT_MOST_S = 60.0
STOP_AT_MOST_S = 20.0

logger = logging.getLogger(__name__)


@dataclass
class _Hosted:
    spacecraft: FleetSpacecraft
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    running: asyncio.Task[None] | None = None


class FleetHost:
    """The running apps, one for each flying spacecraft."""

    def __init__(
        self,
        app: FastAPI,
        read_fleet: Callable[[], Fleet | None],
        build: Callable[[FleetSpacecraft], FastAPI],
    ) -> None:
        """Host on `app` what `build` returns for each spacecraft `read_fleet` says is flying."""
        self._app = app
        self._read_fleet = read_fleet
        self._build = build
        self._hosted: dict[int, _Hosted] = {}
        self._retry_at: dict[int, float] = {}

    async def follow(self) -> None:
        """Start what isn't hosted yet and stop what has been retired, once."""
        fleet = await asyncio.to_thread(self._read_fleet)
        if fleet is None:
            return
        wanted = {each.norad_id: each for each in flying(fleet)}
        changed = [
            norad_id
            for norad_id, hosted in self._hosted.items()
            if norad_id not in wanted or wanted[norad_id].model != hosted.spacecraft.model
        ]
        await self._stop(changed)
        now = asyncio.get_running_loop().time()
        for norad_id, hosted in list(self._hosted.items()):
            if hosted.running is not None and hosted.running.done():
                del self._hosted[norad_id]
                self._retry_at[norad_id] = now + RETRY_AFTER_S
        for norad_id, spacecraft in wanted.items():
            if norad_id not in self._hosted and now >= self._retry_at.get(norad_id, 0):
                await self._start(spacecraft)

    async def stop_all(self) -> None:
        """Stop every app, each saving what it saves at shutdown."""
        await self._stop(list(self._hosted))

    async def _start(self, spacecraft: FleetSpacecraft) -> None:
        hosted = _Hosted(spacecraft)
        ready = asyncio.Event()
        hosted.running = asyncio.create_task(self._run(hosted, ready))
        self._hosted[spacecraft.norad_id] = hosted
        waiting = asyncio.create_task(ready.wait())
        # One that never gets ready mustn't hold up the rest of the fleet.
        await asyncio.wait(
            {waiting, hosted.running},
            return_when=asyncio.FIRST_COMPLETED,
            timeout=START_AT_MOST_S,
        )
        waiting.cancel()

    async def _run(self, hosted: _Hosted, ready: asyncio.Event) -> None:
        spacecraft = hosted.spacecraft
        path = f"/{spacecraft.norad_id}"
        try:
            app = self._build(spacecraft)
            async with app.router.lifespan_context(app):
                mount = Mount(path, app=app)
                self._app.router.routes.append(mount)
                logger.info("%s is hosted at %s", spacecraft.name, path)
                ready.set()
                try:
                    await hosted.stop.wait()
                finally:
                    self._app.router.routes.remove(mount)
        except Exception:
            logger.exception("%s's app failed; it starts again soon", spacecraft.name)

    async def _stop(self, norad_ids: Iterable[int]) -> None:
        stopping = [self._hosted.pop(norad_id) for norad_id in norad_ids]
        for hosted in stopping:
            hosted.stop.set()
        running = {hosted.running for hosted in stopping if hosted.running}
        if not running:
            return
        # One that hangs mustn't keep the host from seeing the next change to the fleet.
        _, hanging = await asyncio.wait(running, timeout=STOP_AT_MOST_S)
        for task in hanging:
            logger.error("An app didn't stop within %s s; it is cancelled", STOP_AT_MOST_S)
            task.cancel()


def fleet_app(
    *,
    title: str,
    read_fleet: Callable[[], Fleet | None],
    build: Callable[[FleetSpacecraft], FastAPI],
    check_every_s: float = CHECK_EVERY_S,
) -> FastAPI:
    """Build the app that hosts `build`'s app for every spacecraft `read_fleet` says is flying.

    It answers once those already in the fleet are up, then looks for changes every
    `check_every_s`. A catalogue number that isn't flying answers 404.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        host = FleetHost(app, read_fleet, build)
        await host.follow()

        async def keep_following() -> None:
            while True:
                await asyncio.sleep(check_every_s)
                try:
                    await host.follow()
                except Exception:
                    logger.exception("The fleet can't be followed; it is tried again")

        follower = asyncio.create_task(keep_following())
        try:
            yield
        finally:
            follower.cancel()
            await asyncio.gather(follower, return_exceptions=True)
            await host.stop_all()

    app = FastAPI(title=title, lifespan=lifespan)
    # Its spacecraft's apps are hosted only while it runs; this is how to see one without that.
    app.state.build = build

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report that the service is up."""
        return {"status": "ok"}

    return app
