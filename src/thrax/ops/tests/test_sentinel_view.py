"""The Sentinel-2 View: a scene cut to an Image's square, read from small GeoTIFFs made here."""

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Literal

import numpy as np
import pytest
import rasterio
from rasterio.io import MemoryFile
from rasterio.vrt import WarpedVRT

from thrax.ops.sentinel_view import (
    ImageFootprint,
    SceneUnreadable,
    SentinelView,
    cut_view,
    sentinel_view,
)
from thrax.ops.tests.scene_files import GROUND, paint, write_scene

SOFIA = (42.7, 23.32)
SVALBARD = (78.0, 12.0)
pytestmark = pytest.mark.filterwarnings(
    "ignore::rasterio.errors.NotGeoreferencedWarning"  # A WebP has no place on the Earth.
)

RED, GREEN, BLUE = (230, 30, 30), (30, 230, 30), (30, 30, 230)


def pixels(view: SentinelView) -> np.ndarray:
    """The View's picture decoded: red, green, blue and alpha, by row and column."""
    with MemoryFile(view.picture) as file, file.open() as picture:
        assert picture.driver == "WEBP"
        colours = picture.read()
    if len(colours) == 4:
        return colours
    # A picture with nothing transparent carries no alpha.
    return np.concatenate([colours, np.full((1, *colours.shape[1:]), 255, dtype=np.uint8)])


def at(picture: np.ndarray, *, east_km: float, north_km: float) -> np.ndarray:
    """The pixel that far from the middle of a north-up picture at 10 m a pixel."""
    middle = picture.shape[1] / 2
    row = int(middle - north_km * 100)
    column = int(middle + east_km * 100)
    return picture[:, row, column].astype(int)


def test_a_view_is_the_globes_square_across_at_10_m_a_pixel(tmp_path):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=24)

    view = cut_view([str(scene)], ImageFootprint(*SOFIA, slant_range_km=500, heading_deg=0))

    # The globe's own figure, in footprint.test.ts: 19.42 km at 500 km.
    assert view.metres_per_pixel == 10
    opaque = pixels(view)[3] == 255
    assert opaque.any(axis=0).sum() == pytest.approx(1942, abs=1)
    assert opaque.any(axis=1).sum() == pytest.approx(1942, abs=1)
    assert opaque.sum() == pytest.approx(1942**2, rel=0.002)


def test_its_corners_outside_the_turned_square_are_transparent(tmp_path):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=32)

    view = cut_view([str(scene)], ImageFootprint(*SOFIA, slant_range_km=500, heading_deg=30))

    # At heading 30° the corners bear 345°, 75°, 165° and 255°, 13.73 km out. At bearings of 15°
    # and 105°, where a square turned the other way has its corners, the edge is 11.2 km out.
    picture = pixels(view)
    assert at(picture, east_km=13.4 * 0.9659, north_km=13.4 * 0.2588)[3] == 255
    assert at(picture, east_km=13.4 * 0.2588, north_km=13.4 * 0.9659)[3] == 0
    assert picture[3, 0, 0] == picture[3, -1, -1] == 0
    assert at(picture, east_km=0, north_km=0)[:3] == pytest.approx(GROUND, abs=6)


# Metres in a degree of latitude and of longitude on WGS-84, worked out by hand at each place.
@pytest.mark.parametrize(
    ("place", "utm_epsg", "north_m_per_deg", "east_m_per_deg"),
    [(SOFIA, 32634, 111_087, 81_936), (SVALBARD, 32633, 111_645, 23_219)],
    ids=["Sofia", "78° N, 3° from the middle of its UTM zone"],
)
def test_north_is_up_and_each_place_is_where_it_should_be(
    tmp_path, place, utm_epsg, north_m_per_deg, east_m_per_deg
):
    latitude, longitude = place
    scene = write_scene(
        tmp_path / "scene.tif",
        utm_epsg=utm_epsg,
        place=place,
        width_km=24,
        marks={
            (latitude + 8000 / north_m_per_deg, longitude): RED,
            (latitude, longitude + 8000 / east_m_per_deg): BLUE,
        },
    )

    picture = pixels(
        cut_view([str(scene)], ImageFootprint(*place, slant_range_km=500, heading_deg=0))
    )

    # Each mark is 300 m wide, so being in it holds the place to 150 m; 3° of grid turn is 420 m.
    assert at(picture, east_km=0, north_km=8)[:3] == pytest.approx(RED, abs=12)
    assert at(picture, east_km=8, north_km=0)[:3] == pytest.approx(BLUE, abs=12)


def test_ground_the_scene_has_no_pixels_for_is_transparent(tmp_path):
    scene = write_scene(
        tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=24, empty_west_of_centre=True
    )

    picture = pixels(
        cut_view([str(scene)], ImageFootprint(*SOFIA, slant_range_km=500, heading_deg=0))
    )

    assert at(picture, east_km=-5, north_km=0)[3] == 0
    assert at(picture, east_km=5, north_km=0)[3] == 255


def test_a_picture_that_would_pass_3000_pixels_is_coarser_and_says_so(tmp_path):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=40)

    # 900 km gives a 34.96 km square: 3000 pixels of 11.65 m.
    view = cut_view([str(scene)], ImageFootprint(*SOFIA, slant_range_km=900, heading_deg=0))

    assert view.metres_per_pixel == pytest.approx(11.65, abs=0.01)
    assert pixels(view).shape[1:] == (3000, 3000)


def test_the_cap_counts_the_room_a_turned_square_needs(tmp_path):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=40)

    # 640 km gives a 24.86 km square, 35.16 km from corner to corner: 3000 pixels of 11.72 m.
    view = cut_view([str(scene)], ImageFootprint(*SOFIA, slant_range_km=640, heading_deg=45))

    assert view.metres_per_pixel == pytest.approx(11.72, abs=0.01)
    opaque = pixels(view)[3] == 255
    assert opaque.any(axis=0).sum() == pytest.approx(3000, abs=4)


@pytest.mark.parametrize(
    ("slant_range_km", "colour"),
    [(900, RED), (1600, GREEN), (2570, GREEN), (3500, BLUE)],
    ids=["11.7 m from 10 m", "20.7 m from 20 m", "33.3 m from 20 m", "45.3 m from 40 m"],
)
def test_it_reads_the_overview_just_finer_than_the_picture(tmp_path, slant_range_km, colour):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=20)
    # Red at 10 m, green at 20 m and blue at 40 m.
    paint(scene, BLUE, then_overviews=[2, 4])
    paint(scene, GREEN, then_overviews=[2])
    paint(scene, RED, then_overviews=[])

    view = cut_view(
        [str(scene)], ImageFootprint(*SOFIA, slant_range_km=slant_range_km, heading_deg=0)
    )

    assert at(pixels(view), east_km=0, north_km=0)[:3] == pytest.approx(colour, abs=12)


OVERHEAD_SOFIA = ImageFootprint(*SOFIA, slant_range_km=500, heading_deg=0)


@pytest.mark.parametrize(
    "scene_url",
    [
        "https://example.com/TCI.tif",
        "http://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com/TCI.tif",
        "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com@example.com/TCI.tif",
        "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com:8443/TCI.tif",
        "https://e84-earth-search-sentinel-data.s3.us-west-2.amazonaws.com.example.com/TCI.tif",
        "/vsicurl/https://example.com/TCI.tif",
        "file:///etc/passwd",
        "/etc/passwd",
        "https://[",
    ],
)
def test_only_element_84s_bucket_is_read(scene_url):
    with pytest.raises(ValueError, match="isn't in Element 84's bucket"):
        sentinel_view([scene_url], OVERHEAD_SOFIA)


def test_a_file_that_only_points_to_another_is_not_opened(tmp_path):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=24)
    pointer = tmp_path / "TCI.tif"
    with rasterio.open(scene) as source, WarpedVRT(source) as virtual:
        pointer.write_bytes(virtual.tags(ns="xml:VRT")["xml:VRT"].encode())
    with rasterio.open(pointer) as opened:
        assert opened.driver == "VRT"

    with pytest.raises(SceneUnreadable):
        cut_view([str(pointer)], OVERHEAD_SOFIA)


@pytest.mark.parametrize("place", [(43.5, 23.32), (0.0, 113.0)], ids=["near", "far away"])
def test_a_footprint_off_the_scene_is_an_error(tmp_path, place):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=2)

    with pytest.raises(SceneUnreadable):
        cut_view([str(scene)], ImageFootprint(*place, slant_range_km=500, heading_deg=0))


@pytest.mark.parametrize("wrong", [{"bands": 1}, {"bands": 4}, {"utm_known": False}], ids=str)
def test_a_file_that_is_no_true_colour_scene_is_an_error(tmp_path, wrong):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=24, **wrong)

    with pytest.raises(SceneUnreadable, match="isn't a true-colour scene"):
        cut_view([str(scene)], OVERHEAD_SOFIA)


def test_a_wide_footprint_is_not_read_at_full_resolution_for_want_of_overviews(tmp_path):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=4)

    with pytest.raises(SceneUnreadable, match="no overview"):
        cut_view([str(scene)], ImageFootprint(*SOFIA, slant_range_km=2570, heading_deg=0))


class SceneServer(ThreadingHTTPServer):
    """Serves `content` by byte ranges, or fails as `answer` says."""

    answer: Literal["file", "error", "never"] = "file"
    content = b""
    bytes_served = 0


@pytest.fixture
def scene_server():

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if server.answer == "never":
                stopped.wait()
                return
            if server.answer == "error":
                self.send_error(503)
                return
            wanted = self.headers.get("Range")
            first, last = 0, len(server.content) - 1
            if wanted:
                start, _, end = wanted.removeprefix("bytes=").partition("-")
                first, last = int(start), min(int(end or last), last)
            self.send_response(206 if wanted else 200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(last - first + 1))
            if wanted:
                self.send_header("Content-Range", f"bytes {first}-{last}/{len(server.content)}")
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(server.content[first : last + 1])
                server.bytes_served += last + 1 - first

        def log_message(self, format, *args):
            pass

    stopped = threading.Event()
    server = SceneServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield server
    stopped.set()
    server.shutdown()
    server.server_close()
    thread.join()


def test_a_request_that_is_never_answered_is_given_up(scene_server):
    scene_server.answer = "never"
    started = time.monotonic()

    with pytest.raises(SceneUnreadable):
        cut_view(
            [f"/vsicurl/http://127.0.0.1:{scene_server.server_port}/TCI.tif"],
            OVERHEAD_SOFIA,
            timeout_s=1,
        )

    assert time.monotonic() - started < 10


def test_a_scene_that_failed_once_is_read_when_asked_again(scene_server, tmp_path):
    scene = write_scene(tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=24)
    scene_server.content = scene.read_bytes()
    path = f"/vsicurl/http://127.0.0.1:{scene_server.server_port}/TCI.tif"
    scene_server.answer = "error"
    with pytest.raises(SceneUnreadable):
        cut_view([path], OVERHEAD_SOFIA)

    scene_server.answer = "file"

    assert pixels(cut_view([path], OVERHEAD_SOFIA)).shape == (4, 1943, 1943)


def test_tiles_in_different_utm_zones_join_with_no_gap(tmp_path):
    # Zones 34 and 35 meet at 24° E. Each tile passes the middle by about 6 km, as real ones do.
    middle = (42.7, 24.0)
    west = write_scene(
        tmp_path / "west.tif", utm_epsg=32634, place=(42.7, 23.85), width_km=36, ground=RED
    )
    east = write_scene(
        tmp_path / "east.tif", utm_epsg=32635, place=(42.7, 24.15), width_km=36, ground=BLUE
    )
    footprint = ImageFootprint(*middle, slant_range_km=500, heading_deg=30)

    picture = pixels(cut_view([str(west), str(east)], footprint))

    # Every pixel more than 20 m inside the 19.42 km square, turned 30°, is there and solid.
    offsets = (np.arange(picture.shape[1]) + 0.5 - picture.shape[1] / 2) * 10
    east_m, north_m = np.meshgrid(offsets, -offsets)
    ahead = north_m * 0.8660 + east_m * 0.5
    right = east_m * 0.8660 - north_m * 0.5
    inside = (np.abs(ahead) < 9690) & (np.abs(right) < 9690)
    assert (picture[3][inside] == 255).all()
    assert at(picture, east_km=-9, north_km=0)[:3] == pytest.approx(RED, abs=12)
    assert at(picture, east_km=9, north_km=0)[:3] == pytest.approx(BLUE, abs=12)


def test_a_tile_with_nothing_of_the_footprint_changes_nothing(tmp_path):
    whole = write_scene(tmp_path / "whole.tif", utm_epsg=32634, place=SOFIA, width_km=24)
    beside = write_scene(tmp_path / "beside.tif", utm_epsg=32634, place=(43.5, 23.32), width_km=24)

    alone = cut_view([str(whole)], OVERHEAD_SOFIA)

    assert cut_view([str(whole), str(beside)], OVERHEAD_SOFIA) == alone


def test_with_one_tile_unreadable_there_is_no_view(tmp_path):
    whole = write_scene(tmp_path / "whole.tif", utm_epsg=32634, place=SOFIA, width_km=24)

    with pytest.raises(SceneUnreadable):
        cut_view([str(whole), str(tmp_path / "missing.tif")], OVERHEAD_SOFIA)


def test_only_the_window_over_the_footprint_is_read(scene_server, tmp_path):
    scene = write_scene(
        tmp_path / "scene.tif", utm_epsg=32634, place=SOFIA, width_km=24, compressed=False
    )
    scene_server.content = scene.read_bytes()

    # A 3.9 km square of a 24 km scene: a fortieth of it, read in whole 2.56 km blocks.
    cut_view(
        [f"/vsicurl/http://127.0.0.1:{scene_server.server_port}/TCI.tif"],
        ImageFootprint(*SOFIA, slant_range_km=100, heading_deg=0),
    )

    assert 0 < scene_server.bytes_served < len(scene_server.content) / 4
