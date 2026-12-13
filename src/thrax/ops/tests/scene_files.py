"""Small stand-ins for a Sentinel-2 true-colour file: 8-bit RGB GeoTIFFs at 10 m in a UTM zone."""

from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import transform

GROUND = (60, 120, 60)
PIXEL_M = 10


def write_scene(
    path: Path,
    *,
    utm_epsg: int,
    place: tuple[float, float],
    width_km: float,
    ground: tuple[int, int, int] = GROUND,
    marks: dict[tuple[float, float], tuple[int, int, int]] | None = None,
    empty_west_of_centre: bool = False,
    bands: int = 3,
    utm_known: bool = True,
    compressed: bool = True,
) -> Path:
    """Write a scene of even ground centred on `place`, with 300 m `marks` of other colours.

    Places are (latitude, longitude) in degrees.
    """
    latitude_deg, longitude_deg = place
    (east,), (north,) = transform("EPSG:4326", f"EPSG:{utm_epsg}", [longitude_deg], [latitude_deg])
    size = round(width_km * 1000 / PIXEL_M)
    west, top = east - size * PIXEL_M / 2, north + size * PIXEL_M / 2
    pixels = np.empty((3, size, size), dtype=np.uint8)
    pixels[:] = np.array(ground, dtype=np.uint8)[:, None, None]
    for (mark_latitude, mark_longitude), colour in (marks or {}).items():
        (x,), (y,) = transform("EPSG:4326", f"EPSG:{utm_epsg}", [mark_longitude], [mark_latitude])
        column, row = round((x - west) / PIXEL_M), round((top - y) / PIXEL_M)
        pixels[:, row - 15 : row + 15, column - 15 : column + 15] = np.array(colour)[:, None, None]
    if empty_west_of_centre:
        pixels[:, :, : size // 2] = 0
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=size,
        height=size,
        count=bands,
        dtype="uint8",
        crs=f"EPSG:{utm_epsg}" if utm_known else None,
        transform=from_origin(west, top, PIXEL_M, PIXEL_M),
        nodata=0,
        tiled=True,
        compress="deflate" if compressed else "none",
    ) as scene:
        scene.write(np.resize(pixels, (bands, size, size)))
    return path


def paint(path: Path, colour: tuple[int, int, int], *, then_overviews: list[int]) -> None:
    """Paint the full resolution one colour, then rebuild only the overviews named.

    Overviews not named keep what they had, so each level can be told by its colour.
    """
    with rasterio.open(path, "r+") as scene:
        for band, value in enumerate(colour, start=1):
            scene.write(np.full(scene.shape, value, dtype=np.uint8), band)
        if then_overviews:
            scene.build_overviews(then_overviews, Resampling.nearest)
