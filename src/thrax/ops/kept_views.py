"""Sentinel-2 Views (D37): each downlinked Image's View, fetched once and kept with its mission."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from psycopg_pool import ConnectionPool
from pydantic import BaseModel

from thrax.ops.earth_search import Scene, SceneSearch, newest_whole
from thrax.ops.images import Image
from thrax.ops.sentinel_view import ImageFootprint, SceneUnreadable, SentinelView
from thrax.spacecraft_model.figures import ModelName

logger = logging.getLogger(__name__)

TRY_AGAIN_AFTER = timedelta(minutes=5)
"""How long an Image without a View, or every Image after a failed read, waits to be tried again."""

NEVER = datetime.min.replace(tzinfo=UTC)

type ViewReader = Callable[[list[str], ImageFootprint], SentinelView]
"""Cuts the View of a footprint from the scenes at addresses in Element 84's bucket.

Raises SceneUnreadable when the read fails, which can be tried again.
"""


class ViewedScene(BaseModel):
    """The scene a View shows, and how finely."""

    id: str
    """For a View joined from several tiles of one overpass, each tile's id, by a space."""
    at: datetime
    """When Sentinel-2 took it."""
    metres_per_pixel: float


class KeptView(BaseModel):
    """What is known of an Image's View, without its picture."""

    fetched_at: datetime
    scene: ViewedScene | None
    """None when no clear overpass of the year before the Image can show its whole footprint."""


class CataloguedImage(Image):
    """An Image as S15 lists it, with its View."""

    sentinel_view: KeptView | None
    """None until one is fetched, and for an Image that hasn't come down."""


@dataclass(frozen=True)
class WaitingImage:
    """A downlinked Image with a footprint and no View yet."""

    mission: str
    number: int
    captured_at: datetime
    footprint: ImageFootprint


class SentinelViews:
    """Every mission's Views in PostgreSQL."""

    def __init__(
        self,
        pool: ConnectionPool,
        model_of: Callable[[str], ModelName | None] = lambda _mission: "6U",
    ) -> None:
        """Keep the Views in the database behind `pool`.

        `model_of` gives the spacecraft model a mission flies, which sets its Images' footprints.
        While it is None the mission's Images wait: a View is kept for good, so it can't be a guess.
        """
        self._pool = pool
        self._model_of = model_of

    def of_mission(self, mission: str) -> dict[int, KeptView]:
        """Return the mission's Views by Image number, without reading a picture."""
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT image_number, fetched_at, scene_id, scene_at, metres_per_pixel "
                "FROM sentinel_view WHERE mission = %s",
                (mission,),
            ).fetchall()
        return {
            number: KeptView(
                fetched_at=fetched_at,
                scene=None
                if scene_id is None
                else ViewedScene(id=scene_id, at=scene_at, metres_per_pixel=metres_per_pixel),
            )
            for number, fetched_at, scene_id, scene_at, metres_per_pixel in rows
        }

    def picture(self, mission: str, number: int) -> bytes | None:
        """Return the WebP of Image `number`'s View; None when it has none."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT picture FROM sentinel_view WHERE mission = %s AND image_number = %s",
                (mission, number),
            ).fetchone()
        return None if row is None else row[0]

    def waiting(self) -> list[WaitingImage]:
        """Return every mission's downlinked Images with no View, the newest down first.

        It goes by when each came down, not its state: deleting one onboard later changes that.
        """
        with self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT mission, number, captured_at, "
                "latitude_deg, longitude_deg, slant_range_km, heading_deg "
                "FROM image WHERE downlinked_at IS NOT NULL "
                "AND num_nulls(latitude_deg, longitude_deg, slant_range_km, heading_deg) = 0 "
                "AND NOT EXISTS (SELECT FROM sentinel_view "
                "WHERE sentinel_view.mission = image.mission AND image_number = number) "
                "ORDER BY downlinked_at DESC, number DESC"
            ).fetchall()
        return [
            WaitingImage(
                mission,
                number,
                captured_at,
                ImageFootprint(*footprint, model=model),
            )
            for mission, number, captured_at, *footprint in rows
            if (model := self._model_of(mission)) is not None
        ]

    def keep(
        self, image: WaitingImage, at: datetime, scenes: list[Scene], view: SentinelView
    ) -> None:
        """Keep the Image's View, fetched `at` from `scenes`, the tiles of one overpass."""
        shown = ViewedScene(
            id=" ".join(scene.id for scene in scenes),
            at=scenes[0].at,
            metres_per_pixel=view.metres_per_pixel,
        )
        self._add(image, KeptView(fetched_at=at, scene=shown), view.picture)

    def keep_no_scene(self, image: WaitingImage, at: datetime) -> None:
        """Keep that there is no clear scene to show, so it isn't asked again."""
        self._add(image, KeptView(fetched_at=at, scene=None), None)

    def _add(self, image: WaitingImage, view: KeptView, picture: bytes | None) -> None:
        scene = view.scene
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO sentinel_view (mission, image_number, fetched_at, scene_id, "
                "scene_at, metres_per_pixel, picture) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    image.mission,
                    image.number,
                    view.fetched_at,
                    scene and scene.id,
                    scene and scene.at,
                    scene and scene.metres_per_pixel,
                    picture,
                ),
            )


class ViewWatcher:
    """Fetches the View of one waiting Image at each check, whatever its mission.

    One watcher serves them all, so a Scenario run's View still comes after the run ends.
    """

    def __init__(
        self,
        views: SentinelViews,
        search: SceneSearch,
        read_view: ViewReader,
        wall_clock: Callable[[], datetime],
    ) -> None:
        """Fill `views` from the scenes `search` finds; `wall_clock` is the real time."""
        self._views = views
        self._search = search
        self._read_view = read_view
        self._wall_clock = wall_clock
        self._tried_at: dict[tuple[str, int], datetime] = {}
        self._quiet_until: datetime | None = None

    def check(self) -> None:
        """Fetch one View, unless the last read failed under five minutes ago."""
        now = self._wall_clock()
        if self._quiet_until is not None and now < self._quiet_until:
            return
        image = self._next(now)
        if image is None:
            return
        self._tried_at[(image.mission, image.number)] = now
        if image.footprint.crosses_180:
            # An outline across the line could mean the small square or the rest of the globe, and
            # Earth Search lacks most scenes there anyway.
            self._views.keep_no_scene(image, now)
            return
        found = self._search.clear_scenes(image.footprint, image.captured_at)
        if found is None:
            self._quiet_until = now + TRY_AGAIN_AFTER
            return
        scenes = newest_whole(found.newest_first, image.footprint)
        if scenes is None:
            if found.whole_year:
                self._views.keep_no_scene(image, now)
            else:
                logger.info(
                    "No whole scene of Image %s of mission %s in an incomplete answer",
                    image.number,
                    image.mission,
                )
            return
        try:
            view = self._read_view([scene.true_colour_url for scene in scenes], image.footprint)
        except SceneUnreadable as error:
            logger.warning("A Sentinel-2 scene can't be read now (%s)", error)
            self._quiet_until = now + TRY_AGAIN_AFTER
            return
        self._views.keep(image, now, scenes, view)

    def _next(self, now: datetime) -> WaitingImage | None:
        """The waiting Image to try: one never tried, else the one tried longest ago."""

        def tried_at(image: WaitingImage) -> datetime:
            return self._tried_at.get((image.mission, image.number), NEVER)

        due = [image for image in self._views.waiting() if now - tried_at(image) >= TRY_AGAIN_AFTER]
        return min(due, key=tried_at, default=None)
