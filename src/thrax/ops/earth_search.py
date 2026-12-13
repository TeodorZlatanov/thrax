"""Earth Search: which Sentinel-2 scene shows an Image's footprint, from Element 84's catalogue."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Annotated, Literal, Protocol

import httpx2
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, ValidationError

from thrax.ops.sentinel_view import ImageFootprint, in_bucket

logger = logging.getLogger(__name__)

EARTH_SEARCH_URL = "https://earth-search.aws.element84.com/v1"
COLLECTION = "sentinel-2-c1-l2a"
"""Collection 1, the one Earth Search's next version keeps."""

CLEAR_BELOW_PCT = 10
"""Cloud over a scene's tile under which it counts as clear: a Thrax assumption."""

LOOK_BACK = timedelta(days=365)
MOST_SCENES = 50

type Ring = list[tuple[float, float]]
"""A closed outline as (longitude, latitude) in degrees."""


@dataclass(frozen=True)
class Scene:
    """One Sentinel-2 scene: one tile of one overpass."""

    id: str
    at: datetime
    """When Sentinel-2 took it."""
    true_colour_url: str
    outlines: list[Ring]
    """Where it has pixels; a tile at the edge of the overpass is only partly filled."""

    def holds(self, footprint: ImageFootprint) -> bool:
        """Whether the footprint's corners and centre all lie where this scene has pixels."""
        places = [(footprint.longitude_deg, footprint.latitude_deg), *footprint.corners()]
        return all(any(_inside(ring, *place) for ring in self.outlines) for place in places)


def _inside(ring: Ring, longitude: float, latitude: float) -> bool:
    """Whether a line east from the place crosses the ring an odd number of times."""
    crossings = 0
    for (from_longitude, from_latitude), (to_longitude, to_latitude) in pairwise(ring):
        if (from_latitude > latitude) == (to_latitude > latitude):
            continue
        along = (latitude - from_latitude) / (to_latitude - from_latitude)
        if from_longitude + along * (to_longitude - from_longitude) > longitude:
            crossings += 1
    return crossings % 2 == 1


def latest_whole(scenes: list[Scene], footprint: ImageFootprint) -> Scene | None:
    """The first of `scenes`, given newest first, that holds the whole footprint by itself."""
    return next((scene for scene in scenes if scene.holds(footprint)), None)


class SceneSearch(Protocol):
    """Earth Search as the ops service sees it, or a fake in tests."""

    def clear_scenes(self, footprint: ImageFootprint, captured_at: datetime) -> list[Scene] | None:
        """Return the clear scenes touching the footprint, newest first; None when not now."""
        ...


class _Polygon(BaseModel):
    type: Literal["Polygon"]
    coordinates: Annotated[list[Ring], Field(min_length=1)]


class _MultiPolygon(BaseModel):
    type: Literal["MultiPolygon"]
    coordinates: list[Annotated[list[Ring], Field(min_length=1)]]


class _Properties(BaseModel):
    datetime: AwareDatetime


def _sentinel_address(url: str) -> str:
    if not in_bucket(url):
        raise ValueError("not in Element 84's bucket")
    return url


class _Asset(BaseModel):
    href: Annotated[str, AfterValidator(_sentinel_address)]


class _Assets(BaseModel):
    visual: _Asset


class _Item(BaseModel):
    id: str
    geometry: Annotated[_Polygon | _MultiPolygon, Field(discriminator="type")]
    properties: _Properties
    assets: _Assets

    def scene(self) -> Scene:
        polygons = (
            [self.geometry.coordinates]
            if isinstance(self.geometry, _Polygon)
            else self.geometry.coordinates
        )
        return Scene(
            id=self.id,
            at=self.properties.datetime,
            true_colour_url=self.assets.visual.href,
            outlines=[rings[0] for rings in polygons],
        )


class _Answer(BaseModel):
    features: list[object]


class EarthSearchClient:
    """Asks Element 84's Earth Search, a STAC API: one POST per search, with no key."""

    def __init__(
        self,
        base_url: str = EARTH_SEARCH_URL,
        *,
        timeout_s: float = 10.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Ask the API at `base_url`; tests hand in a `transport` that answers for it."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._transport = transport

    def clear_scenes(self, footprint: ImageFootprint, captured_at: datetime) -> list[Scene] | None:
        """Return the clear scenes touching the footprint in the year up to `captured_at`.

        They come newest first, at most the newest 50, less any it can't make
        sense of; None when Earth Search can't be read.
        """
        corners = footprint.corners()
        question = {
            "collections": [COLLECTION],
            "intersects": {"type": "Polygon", "coordinates": [[*corners, corners[0]]]},
            "datetime": f"{_utc(captured_at - LOOK_BACK)}/{_utc(captured_at)}",
            "query": {"eo:cloud_cover": {"lt": CLEAR_BELOW_PCT}},
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
            "limit": MOST_SCENES,
        }
        try:
            with httpx2.Client(transport=self._transport, timeout=self._timeout_s) as client:
                response = client.post(f"{self._base_url}/search", json=question)
                response.raise_for_status()
                found = _Answer.model_validate(response.json())
        except (httpx2.HTTPError, ValueError) as error:
            # A pydantic ValidationError is a ValueError, as is JSON that won't decode.
            logger.warning("Earth Search can't be read now (%s)", error)
            return None
        scenes = []
        for feature in found.features:
            try:
                scenes.append(_Item.model_validate(feature).scene())
            except ValidationError as error:
                logger.warning("Earth Search gave a scene that can't be read (%s)", error)
        # No scene at all is an answer that is kept; none that can be read isn't one.
        return scenes if scenes or not found.features else None


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
