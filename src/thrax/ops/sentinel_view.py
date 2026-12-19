"""The Sentinel-2 View (F56): real Sentinel-2 ground, cut to the square an Image covered."""

import math
import warnings
from dataclasses import dataclass
from urllib.parse import urlsplit

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import NotGeoreferencedWarning, RasterioError
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from rasterio.warp import reproject, transform, transform_bounds
from rasterio.windows import Window, from_bounds, intersect

from thrax.astro.image_geometry import Optics
from thrax.spacecraft_model.figures import MODEL_FILES, ModelName, load_spacecraft_model


def optics_of(model: ModelName) -> Optics:
    """Return the optics of the imager a spacecraft model carries."""
    imager = load_spacecraft_model(model).imager
    return Optics(
        focal_length_mm=imager.focal_length_mm.value,
        pixel_pitch_um=imager.pixel_pitch_um.value,
        pixels_across=int(imager.pixels_across.value),
    )


OPTICS: dict[ModelName, Optics] = {model: optics_of(model) for model in MODEL_FILES}

SCENE_HOST = "e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com"
"""Element 84's bucket. A scene's address comes from a search, so no other host is asked.

GDAL can't be told to refuse a redirect, so the bucket itself could still send a read elsewhere.
"""

REQUEST_TIMEOUT_S = 20

FINEST_METRES_PER_PIXEL = 10.0
"""A true-colour scene's own pixel, so a View is never finer."""

MOST_PIXELS_ACROSS = 3000
"""A View's most pixels across; a wider footprint is shown coarser."""

WEBP_QUALITY = 80

GRID_SPACING_M = 2000


class SceneUnreadable(Exception):
    """The scene couldn't be fetched, isn't a true-colour file, or is nowhere near the footprint."""


@dataclass(frozen=True)
class ImageFootprint:
    """The square of ground an Image covers, as its capture report gives it and the globe draws it.

    The report doesn't say which way the imager was tilted, so the square isn't stretched by it.
    """

    latitude_deg: float
    longitude_deg: float
    slant_range_km: float
    heading_deg: float
    model: ModelName = "6U"
    """The spacecraft model whose imager took it."""

    @property
    def side_m(self) -> float:
        """The detector line's angle times the slant range: 19.4 km at 500 km for the 6U."""
        optics = OPTICS[self.model]
        return optics.pixels_across * optics.pixel_angle_rad * self.slant_range_km * 1000

    @property
    def projection(self) -> str:
        """A map in metres round the centre: distances and bearings from it are true anywhere."""
        return (
            f"+proj=aeqd +lat_0={self.latitude_deg} +lon_0={self.longitude_deg}"
            " +datum=WGS84 +units=m"
        )

    @property
    def crosses_180(self) -> bool:
        """Whether the square lies across the 180° line, or round a pole."""
        longitudes = [longitude for longitude, _ in self.corners()]
        return max(longitudes) - min(longitudes) > 180

    def corners(self) -> list[tuple[float, float]]:
        """The square's corners in order round it, as (longitude, latitude) in degrees."""
        return self._places([(1, -1), (1, 1), (-1, 1), (-1, -1)])

    def grid(self) -> list[tuple[float, float]]:
        """Places at most 2 km apart all over the square, its corners and centre among them."""
        half_steps = math.ceil(self.side_m / 2 / GRID_SPACING_M)
        steps = [step / half_steps for step in range(-half_steps, half_steps + 1)]
        return self._places([(ahead, right) for ahead in steps for right in steps])

    def _places(self, offsets: list[tuple[float, float]]) -> list[tuple[float, float]]:
        """Each (ahead, right) of the centre, in half sides, as (longitude, latitude)."""
        turn = math.radians(self.heading_deg)
        half_m = self.side_m / 2
        east = [
            (ahead * math.sin(turn) + right * math.cos(turn)) * half_m for ahead, right in offsets
        ]
        north = [
            (ahead * math.cos(turn) - right * math.sin(turn)) * half_m for ahead, right in offsets
        ]
        longitudes, latitudes = transform(self.projection, "EPSG:4326", east, north)
        return list(zip(longitudes, latitudes, strict=True))


@dataclass(frozen=True)
class SentinelView:
    """A View's picture, a WebP, north up, and the size of its pixels on the ground."""

    picture: bytes
    metres_per_pixel: float


def sentinel_view(scene_urls: list[str], footprint: ImageFootprint) -> SentinelView:
    """Return the View of `footprint` from the true-colour files of one overpass's tiles.

    Raises ValueError for an address outside Element 84's bucket, and SceneUnreadable when a read
    fails.
    """
    for url in scene_urls:
        if not in_bucket(url):
            raise ValueError(f"{url} isn't in Element 84's bucket")
    return cut_view([f"/vsicurl/{url}" for url in scene_urls], footprint)


def in_bucket(url: str) -> bool:
    """Whether `url` is an HTTPS address in Element 84's bucket."""
    try:
        address = urlsplit(url)
    except ValueError:
        return False
    return (address.scheme, address.netloc) == ("https", SCENE_HOST)


def cut_view(
    scene_paths: list[str], footprint: ImageFootprint, *, timeout_s: int = REQUEST_TIMEOUT_S
) -> SentinelView:
    """Cut the footprint's square out of the GeoTIFFs at `scene_paths`, any paths GDAL can open.

    Where they overlap, the more solid pixel shows, or else the first one's. Each request over the
    network gets `timeout_s`. Raises SceneUnreadable when a read fails, rather than return a View
    with a tile missing.
    """
    options = {
        "GDAL_HTTP_TIMEOUT": timeout_s,
        # Without it GDAL also asks for a listing of the scene's folder, and for sidecar files.
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        # GDAL remembers an address that failed, so it would fail again without being asked.
        "CPL_VSIL_CURL_NON_CACHED": "/vsicurl/",
    }
    try:
        with rasterio.Env(**options):
            return _cut(scene_paths, footprint)
    except RasterioError as error:
        raise SceneUnreadable(f"Couldn't read {', '.join(scene_paths)}: {error}") from error


def _cut(scene_paths: list[str], footprint: ImageFootprint) -> SentinelView:
    turn = math.radians(footprint.heading_deg)
    # North up, a turned square needs a wider picture.
    width_m = footprint.side_m * (abs(math.cos(turn)) + abs(math.sin(turn)))
    metres_per_pixel = max(FINEST_METRES_PER_PIXEL, width_m / MOST_PIXELS_ACROSS)
    size = min(math.ceil(width_m / metres_per_pixel), MOST_PIXELS_ACROSS)
    ground = np.zeros((4, size, size), dtype=np.uint8)
    for path in scene_paths:
        tile = _read_tile(path, footprint, size, metres_per_pixel)
        # A tile's edge pixels are part see-through, so the more solid of two overlapping ones wins.
        ground = np.where(tile[3] > ground[3], tile, ground)
    if not ground[3].any():
        raise SceneUnreadable(f"{', '.join(scene_paths)} shows nothing of the footprint")
    ground[3][~_inside_square(size, metres_per_pixel, footprint)] = 0
    return SentinelView(picture=_webp(ground), metres_per_pixel=metres_per_pixel)


def _read_tile(
    scene_path: str, footprint: ImageFootprint, size: int, metres_per_pixel: float
) -> np.ndarray:
    """Read what one scene has of a picture `size` pixels square, north up round the footprint.

    Red, green, blue and alpha; transparent where the scene has no pixels.
    """
    half_m = size * metres_per_pixel / 2
    picture = np.zeros((4, size, size), dtype=np.uint8)
    with _open_at(scene_path, metres_per_pixel) as scene:
        # Two pixels more each way, for the edges to blend with their neighbours.
        reach_m = half_m + 2 * metres_per_pixel
        window = _window_over(
            scene,
            transform_bounds(footprint.projection, scene.crs, -reach_m, -reach_m, reach_m, reach_m),
        )
        if window is None:
            return picture
        colours = scene.read(window=window)
        # Black in every band is where the scene has no data.
        seen = np.where(colours.any(axis=0, keepdims=True), 255, 0).astype(np.uint8)
        reproject(
            np.concatenate([colours, seen]),
            picture,
            src_transform=scene.window_transform(window),
            src_crs=scene.crs,
            src_alpha=4,
            dst_transform=from_origin(-half_m, half_m, metres_per_pixel, metres_per_pixel),
            dst_crs=footprint.projection,
            dst_alpha=4,
            resampling=Resampling.bilinear,
        )
    return picture


def _open_at(scene_path: str, metres_per_pixel: float) -> rasterio.DatasetReader:
    """Open the scene at its coarsest level that is still no coarser than `metres_per_pixel`.

    Left to choose for itself, GDAL's warp reads a wide footprint at full resolution, over 1 GB.
    """
    with _open_geotiff(scene_path) as scene:
        if scene.crs is None or scene.dtypes != ("uint8", "uint8", "uint8"):
            raise SceneUnreadable(f"{scene_path} isn't a true-colour scene")
        finest = scene.res[0]
        fine_enough = [
            level
            for level, factor in enumerate(scene.overviews(1))
            if factor * finest <= metres_per_pixel
        ]
    if fine_enough:
        return _open_geotiff(scene_path, overview_level=fine_enough[-1])
    if metres_per_pixel >= 2 * finest:
        raise SceneUnreadable(f"{scene_path} has no overview for {metres_per_pixel:.0f} m a pixel")
    return _open_geotiff(scene_path)


def _open_geotiff(path: str, **options: int) -> rasterio.DatasetReader:
    """Open a GeoTIFF and nothing else: a VRT, say, can point to files on other hosts."""
    return rasterio.open(path, driver="GTiff", **options)


def _window_over(
    scene: rasterio.DatasetReader, bounds: tuple[float, float, float, float]
) -> Window | None:
    """The scene's whole pixels within `bounds`, in its own coordinates; None when it has none."""
    if not all(math.isfinite(bound) for bound in bounds):
        return None
    wanted = from_bounds(*bounds, transform=scene.transform).round_offsets().round_lengths()
    whole = Window.from_slices((0, scene.height), (0, scene.width))
    return wanted.intersection(whole) if intersect(wanted, whole) else None


def _inside_square(size: int, metres_per_pixel: float, footprint: ImageFootprint) -> np.ndarray:
    """Which pixels of a north-up picture have their middle inside the footprint's square."""
    offsets = (np.arange(size) + 0.5 - size / 2) * metres_per_pixel
    east, north = offsets[None, :], -offsets[:, None]
    turn = math.radians(footprint.heading_deg)
    ahead = north * math.cos(turn) + east * math.sin(turn)
    right = east * math.cos(turn) - north * math.sin(turn)
    half_m = footprint.side_m / 2
    return (np.abs(ahead) <= half_m) & (np.abs(right) <= half_m)


def _webp(picture: np.ndarray) -> bytes:
    """Encode red, green, blue and alpha as a WebP."""
    bands, height, width = picture.shape
    with warnings.catch_warnings(), MemoryFile() as file:
        # A WebP has no place on the Earth, and doesn't need one.
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with file.open(
            driver="WEBP",
            width=width,
            height=height,
            count=bands,
            dtype="uint8",
            QUALITY=WEBP_QUALITY,
        ) as webp:
            webp.write(picture)
        return file.read()
