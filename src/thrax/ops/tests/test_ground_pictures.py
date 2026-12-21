"""Ground pictures: asked for once a tile, kept, and shown while NASA GIBS doesn't answer."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fastapi.testclient import TestClient

from thrax.ops.app import create_app
from thrax.ops.ground_pictures import GibsClient, GroundPictures, Tile
from thrax.ops.tests.fakes import FakeFlightDynamics, FakeStations, FakeYamcs

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
PICTURE = b"\xff\xd8\xff\xe0 a picture of the ground"


class Gibs:
    """NASA GIBS for a test: what it is asked, and what it answers."""

    def __init__(self) -> None:
        """Answer every tile with a picture."""
        self.asked: list[str] = []
        self.answer = httpx2.Response(200, content=PICTURE)
        self.at_once = 0
        self.most_at_once = 0

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        """Answer a moment later, as a network does."""
        self.asked.append(request.url.path)
        self.at_once += 1
        self.most_at_once = max(self.most_at_once, self.at_once)
        await asyncio.sleep(0.01)
        self.at_once -= 1
        return httpx2.Response(self.answer.status_code, content=self.answer.content)


@pytest.fixture
def gibs() -> Gibs:
    return Gibs()


class Clock:
    """A wall clock a test moves."""

    def __init__(self) -> None:
        """Start at noon."""
        self.now = NOW

    def __call__(self) -> datetime:
        """Return the time now."""
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def pictures(tmp_path, gibs, clock) -> GroundPictures:
    return GroundPictures(tmp_path, client_of(gibs), clock)


def client_of(gibs: Gibs) -> GibsClient:
    return GibsClient("https://gibs.test/", transport=httpx2.MockTransport(gibs))


@pytest.fixture
def ops(database_url, pictures):
    app = create_app(
        database_url=database_url,
        stations=FakeStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=FakeYamcs(),
        now=lambda: NOW,
        ground_pictures=pictures,
    )
    with TestClient(app) as client:
        yield client


def test_a_tile_is_fetched_once_and_kept(ops, gibs):
    first = ops.get("/ground-pictures/7/21/90")
    second = ops.get("/ground-pictures/7/21/90")

    assert first.status_code == second.status_code == 200
    assert first.content == second.content == PICTURE
    assert first.headers["content-type"] == "image/jpeg"
    assert "immutable" in first.headers["cache-control"]
    assert gibs.asked == [
        "/wmts/epsg4326/best/BlueMarble_ShadedRelief_Bathymetry/default/500m/7/21/90.jpeg"
    ]


@pytest.mark.parametrize(
    "tile", ["2/0/0", "8/0/0", "3/5/0", "3/0/10", "7/80/0", "7/0/160", "7/-1/0", "a/0/0"]
)
def test_a_tile_off_the_map_is_refused_and_never_asked_for(ops, gibs, tile):
    assert ops.get(f"/ground-pictures/{tile}").status_code == 404
    assert gibs.asked == []


def test_a_failure_is_told_with_when_to_try_again(ops, gibs):
    gibs.answer = httpx2.Response(500)

    refused = ops.get("/ground-pictures/7/21/90")

    assert refused.status_code == 503
    assert refused.json() == {"detail": "NASA GIBS isn't answering."}
    assert refused.headers["retry-after"] == "300"
    assert ops.get("/health").status_code == 200


def test_without_a_place_to_keep_them_there_are_no_pictures(database_url):
    app = create_app(
        database_url=database_url,
        stations=FakeStations(),
        flight_dynamics=FakeFlightDynamics(),
        yamcs=FakeYamcs(),
        now=lambda: NOW,
    )
    with TestClient(app) as client:
        assert client.get("/ground-pictures/7/21/90").status_code == 503


async def together(*waiting):
    return await asyncio.gather(*waiting)


def test_two_browsers_asking_at_once_ask_nasa_once(pictures, gibs):
    tile = Tile(7, 21, 90)

    answers = asyncio.run(together(pictures.picture(tile), pictures.picture(tile)))

    assert answers == [PICTURE, PICTURE]
    assert len(gibs.asked) == 1


def test_no_more_than_six_tiles_are_asked_for_at_once(pictures, gibs):
    asyncio.run(together(*(pictures.picture(Tile(7, 21, column)) for column in range(20))))

    assert len(gibs.asked) == 20
    assert gibs.most_at_once == 6


def test_after_a_failure_nasa_rests_five_minutes_and_kept_tiles_still_show(pictures, gibs, clock):
    async def through_a_failure():
        seen = [await pictures.picture(Tile(5, 3, 20))]
        gibs.answer = httpx2.Response(503)
        seen.append(await pictures.picture(Tile(5, 3, 21)))
        gibs.answer = httpx2.Response(200, content=PICTURE)
        clock.now += timedelta(minutes=4, seconds=59)
        seen.append(await pictures.picture(Tile(5, 3, 21)))
        seen.append(await pictures.picture(Tile(5, 3, 20)))
        clock.now += timedelta(seconds=1)
        seen.append(await pictures.picture(Tile(5, 3, 21)))
        return seen

    assert asyncio.run(through_a_failure()) == [PICTURE, None, None, PICTURE, PICTURE]
    assert len(gibs.asked) == 3


def test_tiles_waiting_for_a_turn_ask_nothing_once_nasa_has_failed(pictures, gibs):
    gibs.answer = httpx2.Response(500)

    answers = asyncio.run(
        together(*(pictures.picture(Tile(7, 21, column)) for column in range(20)))
    )

    assert answers == [None] * 20
    assert len(gibs.asked) == 6


@pytest.mark.parametrize("answer", [b"<html>busy</html>", b"", PICTURE + b"0" * 1_000_000])
def test_only_a_picture_is_kept(pictures, gibs, tmp_path, answer):
    gibs.answer = httpx2.Response(200, content=answer)

    assert asyncio.run(pictures.picture(Tile(3, 1, 5))) is None
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


def test_a_network_that_is_down_is_a_failure(tmp_path, clock):
    def refuse(request):
        raise httpx2.ConnectError("no network", request=request)

    source = GibsClient("https://gibs.test", transport=httpx2.MockTransport(refuse))

    assert asyncio.run(GroundPictures(tmp_path, source, clock).picture(Tile(3, 1, 5))) is None


def test_an_answer_that_never_ends_is_given_up(tmp_path, clock):
    class Trickle(httpx2.AsyncByteStream):
        """A picture that arrives a little at a time, each piece well within a read's timeout."""

        async def __aiter__(self):
            """Send a byte every few milliseconds, for much longer than the timeout."""
            for _ in range(200):
                await asyncio.sleep(0.01)
                yield b"."

    async def trickle(request):
        return httpx2.Response(200, stream=Trickle())

    source = GibsClient("https://gibs.test", timeout_s=0.1, transport=httpx2.MockTransport(trickle))

    assert asyncio.run(GroundPictures(tmp_path, source, clock).picture(Tile(3, 1, 5))) is None


def test_a_folder_that_cant_be_written_still_shows_the_picture(tmp_path, gibs, clock):
    blocked = tmp_path / "a file, not a folder"
    blocked.write_text("")

    pictures = GroundPictures(blocked / "tiles", client_of(gibs), clock)

    assert asyncio.run(pictures.picture(Tile(3, 1, 5))) == PICTURE
