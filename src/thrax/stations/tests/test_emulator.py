import math
import socket
import time
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from thrax.astro.frames import greenwich_mean_sidereal_time
from thrax.astro.look_angles import earth_fixed_position
from thrax.astro.vector import Vector
from thrax.ground_stations.catalogue import load_station_catalogue
from thrax.stations.app import create_app
from thrax.stations.emulator import GroundStationEmulator
from thrax.stations.simulator_position import PositionReading

STATIONS = load_station_catalogue()
PLANA = next(station for station in STATIONS if station.id == "plana")
NOW = datetime(2026, 10, 29, 9, 0, tzinfo=UTC)
FRAME = b"\x2b\x20" + bytes(254)


def overhead(station, utc: datetime, *, altitude_km: float = 500) -> Vector:
    """The TEME position straight above `station` at `utc`, `altitude_km` up."""
    ground = earth_fixed_position(station.position())
    scale = (ground.magnitude() + altitude_km) / ground.magnitude()
    angle = greenwich_mean_sidereal_time(utc)
    x, y = ground.x * scale, ground.y * scale
    return Vector(
        x * math.cos(angle) - y * math.sin(angle),
        x * math.sin(angle) + y * math.cos(angle),
        ground.z * scale,
    )


def antipode(position: Vector) -> Vector:
    return Vector(-position.x, -position.y, -position.z)


class FakeYamcs:
    def __init__(self) -> None:
        self.frames: list[bytes] = []

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def send(self, frame: bytes) -> bool:
        self.frames.append(frame)
        return True


def test_a_frame_is_forwarded_while_a_station_has_the_spacecraft_in_view():
    yamcs = FakeYamcs()
    emulator = GroundStationEmulator(STATIONS, yamcs.send)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    forwarded = emulator.receive(FRAME, NOW)

    assert forwarded
    assert yamcs.frames == [FRAME]
    assert emulator.last_forwarded is not None
    assert emulator.last_forwarded.station == PLANA


def test_the_station_with_the_spacecraft_highest_comes_first():
    emulator = GroundStationEmulator(STATIONS, FakeYamcs().send)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    in_view = emulator.in_view(NOW)

    # The SatNOGS station is 3 km from Plana, so it sees the spacecraft too, a little lower.
    assert [seen.station.id for seen in in_view][:2] == ["plana", "satnogs-4111"]
    assert in_view[0].elevation_deg > 89


def test_a_frame_is_dropped_when_no_station_can_see_the_spacecraft():
    yamcs = FakeYamcs()
    emulator = GroundStationEmulator(STATIONS, yamcs.send)
    emulator.update_position(NOW, antipode(overhead(PLANA, NOW)))

    assert not emulator.receive(FRAME, NOW)
    assert yamcs.frames == []


def test_a_frame_is_dropped_without_a_position():
    yamcs = FakeYamcs()
    emulator = GroundStationEmulator(STATIONS, yamcs.send)
    emulator.update_position(NOW, None)

    assert not emulator.receive(FRAME, NOW)
    assert yamcs.frames == []


def test_a_frame_is_dropped_when_the_position_is_more_than_3_seconds_old():
    yamcs = FakeYamcs()
    emulator = GroundStationEmulator(STATIONS, yamcs.send)
    emulator.update_position(NOW, overhead(PLANA, NOW))

    assert not emulator.receive(FRAME, NOW + timedelta(seconds=3.5))
    assert yamcs.frames == []


def a_free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_contact_reports_the_stations_in_view_and_the_last_frame():
    yamcs = FakeYamcs()
    port = a_free_udp_port()
    app = create_app(
        stations=STATIONS,
        read_position=lambda: PositionReading(utc=NOW, teme_km=overhead(PLANA, NOW)),
        yamcs_link=yamcs,
        frames_port=port,
        now=lambda: NOW,
        position_every_s=0.01,
    )

    with TestClient(app) as client:
        deadline = time.monotonic() + 2
        while not yamcs.frames and time.monotonic() < deadline:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as simulator:
                simulator.sendto(FRAME, ("127.0.0.1", port))
            time.sleep(0.05)
        contact = client.get("/contact").json()

    assert yamcs.frames[0] == FRAME
    assert contact["via"] == "plana"
    assert contact["in_view"][0]["name"] == "Plana"
    assert contact["last_frame"]["station_id"] == "plana"


def test_contact_without_a_position_has_nothing_in_view():
    app = create_app(
        stations=STATIONS,
        read_position=lambda: None,
        yamcs_link=FakeYamcs(),
        frames_port=None,
        now=lambda: NOW,
        position_every_s=0.01,
    )

    with TestClient(app) as client:
        contact = client.get("/contact").json()

    assert contact == {
        "kind": "contact",
        "utc": "2026-10-29T09:00:00Z",
        "in_view": [],
        "via": None,
        "last_frame": None,
    }
