"""The HTTP endpoints of the Images: the catalogue, their pictures, their downlinks and store."""

import math
from datetime import timedelta

from fastapi import FastAPI, HTTPException, Response
from psycopg_pool import ConnectionPool

from thrax.ops.ground_pictures import GroundPictures, Tile
from thrax.ops.images import (
    LOOK_BACK,
    FileDownlink,
    Image,
    Images,
    PayloadStore,
    file_downlinks,
    of_mission,
    payload_store,
)
from thrax.ops.kept_views import CataloguedImage, SentinelViews
from thrax.ops.logbook import LIVE
from thrax.ops.missions import Mission, Missions


def add_image_routes(
    app: FastAPI,
    *,
    pool: ConnectionPool,
    missions: Missions,
    sentinel_views: SentinelViews,
    ground_pictures: GroundPictures | None,
) -> None:
    """Add the endpoints of the Images of `missions`, read through `pool`, to `app`.

    Without `ground_pictures`, every tile of the ground is answered as unavailable.
    """

    @app.get("/images")
    def list_images(mission: Mission = LIVE) -> list[CataloguedImage]:
        """Return the mission's Image catalogue, newest first."""
        views = sentinel_views.of_mission(mission)
        return [
            CataloguedImage(
                **image.model_dump(exclude=set(Image.model_computed_fields)),
                sentinel_view=views.get(image.number),
            )
            for image in Images(pool, mission).all()
        ]

    @app.get(
        "/images/{number}/sentinel-view",
        response_class=Response,
        responses={
            200: {"content": {"image/webp": {}}},
            404: {"description": "No View of this Image"},
        },
    )
    def read_sentinel_view(number: int, mission: Mission = LIVE) -> Response:
        """Return the picture of an Image's Sentinel-2 View."""
        picture = sentinel_views.picture(mission, number)
        if picture is None:
            raise HTTPException(404, f"Image {number} has no Sentinel-2 View")
        return Response(picture, media_type="image/webp")

    @app.get(
        "/ground-pictures/{level:int}/{row:int}/{column:int}",
        response_class=Response,
        responses={
            200: {"content": {"image/jpeg": {}}},
            404: {"description": "Not a tile of the map"},
            503: {"description": "Not kept, and NASA GIBS isn't answering"},
        },
    )
    async def read_ground_picture(level: int, row: int, column: int) -> Response:
        """Return one tile of NASA's Blue Marble, the ground under the imager."""
        tile = Tile(level, row, column)
        if not tile.on_the_map:
            raise HTTPException(404, "The map has no such tile")
        picture = None if ground_pictures is None else await ground_pictures.picture(tile)
        if picture is None:
            rests = timedelta() if ground_pictures is None else ground_pictures.rests_for()
            raise HTTPException(
                503,
                "NASA GIBS isn't answering.",
                headers={"Retry-After": str(math.ceil(rests.total_seconds()))},
            )
        return Response(
            picture,
            media_type="image/jpeg",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @app.get("/file-downlinks")
    def list_file_downlinks(mission: Mission = LIVE) -> list[FileDownlink]:
        """Return the mission's File Downlinks of the last 7 days, newest first."""
        records = missions.of(mission)
        since = records.now() - LOOK_BACK
        transfers = records.yamcs.file_transfers(since)
        if transfers is None:
            raise HTTPException(503, "Yamcs isn't responding.")
        return file_downlinks(
            of_mission(transfers, mission),
            records.yamcs.commands_since(since) or [],
            Images(pool, mission).all(),
        )

    @app.get("/payload-store")
    def read_payload_store(mission: Mission = LIVE) -> PayloadStore:
        """Return the mission's Payload Store, as its newest live Housekeeping gives it."""
        return payload_store(
            missions.of(mission).yamcs, Images(pool, mission).newest_file_list_at()
        )
