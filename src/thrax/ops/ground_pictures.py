"""Ground pictures (D40): NASA's Blue Marble under the imager, asked for once a tile and kept.

The pictures are cloud-free and years old, the same for every spacecraft. A tile is fetched the
first time someone looks at it, and nothing is fetched ahead.
"""

import asyncio
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

import httpx2

logger = logging.getLogger(__name__)

GIBS_URL = "https://gibs.earthdata.nasa.gov"
LAYER = "wmts/epsg4326/best/BlueMarble_ShadedRelief_Bathymetry/default/500m"

COARSEST_LEVEL, FINEST_LEVEL = 3, 7
COARSEST_ROWS, COARSEST_COLUMNS = 5, 10
"""At level 3 a tile is 36° wide; each level halves that."""

ASK_AT_ONCE = 6
ASK_AGAIN_AFTER = timedelta(minutes=5)
"""How long NASA GIBS rests after a failure, and with it every tile not yet kept."""

JPEG_STARTS_WITH = b"\xff\xd8\xff"
LARGEST_BYTES = 1_000_000


@dataclass(frozen=True)
class Tile:
    """One square of the map: its level, its row from the north and its column from 180° west."""

    level: int
    row: int
    column: int

    @property
    def on_the_map(self) -> bool:
        """Whether the map has this tile, at a level Thrax shows."""
        finer = self.level - COARSEST_LEVEL
        return (
            COARSEST_LEVEL <= self.level <= FINEST_LEVEL
            and 0 <= self.row < COARSEST_ROWS * 2**finer
            and 0 <= self.column < COARSEST_COLUMNS * 2**finer
        )


class GroundPictureSource(Protocol):
    """NASA GIBS as the ops service sees it, or a fake in tests."""

    async def tile(self, tile: Tile) -> bytes | None:
        """Return the tile's JPEG; None when it can't be had now."""
        ...

    async def close(self) -> None:
        """Let go of the connections."""
        ...


class GibsClient:
    """Reads NASA's Global Imagery Browse Services: one GET per tile, with no key."""

    def __init__(
        self,
        base_url: str = GIBS_URL,
        *,
        timeout_s: float = 10.0,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        """Ask the service at `base_url`; tests hand in a `transport` that answers for it."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._client = httpx2.AsyncClient(transport=transport, timeout=timeout_s)

    async def tile(self, tile: Tile) -> bytes | None:
        """Return the tile's JPEG; None when GIBS doesn't answer with one."""
        try:
            # The client's own timeout is for each read, so an answer that trickles in never ends.
            async with asyncio.timeout(self._timeout_s):
                response = await self._client.get(
                    f"{self._base_url}/{LAYER}/{tile.level}/{tile.row}/{tile.column}.jpeg"
                )
            response.raise_for_status()
        except (httpx2.HTTPError, TimeoutError) as error:
            logger.warning("NASA GIBS can't give a ground picture now (%r)", error)
            return None
        picture = response.content
        if not picture.startswith(JPEG_STARTS_WITH) or len(picture) > LARGEST_BYTES:
            logger.warning("NASA GIBS answered with something other than a ground picture")
            return None
        return picture

    async def close(self) -> None:
        """Close the connections kept open between tiles."""
        await self._client.aclose()


class GroundPictures:
    """The tiles kept in a folder, and the one place that asks `source` for more."""

    def __init__(
        self, folder: Path, source: GroundPictureSource, wall_clock: Callable[[], datetime]
    ) -> None:
        """Keep tiles under `folder`, which only this service writes."""
        self._folder = folder
        self._source = source
        self._wall_clock = wall_clock
        self._turns = asyncio.Semaphore(ASK_AT_ONCE)
        self._asking: dict[Tile, asyncio.Task[bytes | None]] = {}
        self._quiet_until: datetime | None = None

    async def picture(self, tile: Tile) -> bytes | None:
        """Return the tile's JPEG, kept or fetched now; None while NASA GIBS isn't answering.

        Whoever asks for the same tile meanwhile waits for the same answer, and one who gives up
        doesn't cancel it for the others.
        """
        kept = await asyncio.to_thread(self._kept, tile)
        if kept is not None:
            return kept
        asking = self._asking.get(tile)
        if asking is None:
            asking = asyncio.create_task(self._ask(tile))
            self._asking[tile] = asking
            asking.add_done_callback(lambda _: self._asking.pop(tile, None))
        return await asyncio.shield(asking)

    def rests_for(self) -> timedelta:
        """Return how long until NASA GIBS is asked again; zero when it may be asked now."""
        if self._quiet_until is None:
            return timedelta()
        return max(timedelta(), self._quiet_until - self._wall_clock())

    async def close(self) -> None:
        """Drop what is still being asked for, and the connections."""
        asking = list(self._asking.values())
        for each in asking:
            each.cancel()
        await asyncio.gather(*asking, return_exceptions=True)
        await self._source.close()

    async def _ask(self, tile: Tile) -> bytes | None:
        async with self._turns:
            # Read only now: whoever waited for a turn may have waited through a failure.
            if self.rests_for():
                return None
            picture = await self._source.tile(tile)
            if picture is None:
                self._quiet_until = self._wall_clock() + ASK_AGAIN_AFTER
                return None
            await asyncio.to_thread(self._keep, tile, picture)
            return picture

    def _path(self, tile: Tile) -> Path:
        return self._folder / str(tile.level) / str(tile.row) / f"{tile.column}.jpeg"

    def _kept(self, tile: Tile) -> bytes | None:
        try:
            return self._path(tile).read_bytes()
        except OSError:
            # Not kept yet, or a folder that can't be read, which `_keep` reports.
            return None

    def _keep(self, tile: Tile, picture: bytes) -> None:
        path = self._path(tile)
        unfinished = path.with_suffix(".part")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            unfinished.write_bytes(picture)
            # Renamed whole, so a stop half way never leaves half a picture to be shown.
            os.replace(unfinished, path)
        except OSError:
            logger.exception("A ground picture can't be kept in %s", self._folder)
