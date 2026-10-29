"""HTTP interface of the Ground Station Emulator, and the UDP links it carries Frames on."""

import asyncio
import logging
import os
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Literal, Protocol

from fastapi import FastAPI
from pydantic import BaseModel

from thrax.ground_stations.catalogue import GroundStation, load_station_catalogue
from thrax.links.udp import UdpFrameLink
from thrax.stations.emulator import GroundStationEmulator
from thrax.stations.simulator_position import PositionReading, SimulatorPosition

POSITION_EVERY_S = 1.0

logger = logging.getLogger(__name__)


class FrameLink(Protocol):
    """Where forwarded Frames go: Yamcs, or a fake in tests."""

    def start(self) -> None:
        """Get ready to send."""

    def stop(self) -> None:
        """Stop sending and let go of resources."""

    def send(self, frame: bytes) -> bool:
        """Send one Frame; return whether it left."""
        ...


class StationInView(BaseModel):
    """A station with BALKAN-2-SIM above its elevation mask."""

    id: str
    name: str
    elevation_deg: float


class LastFrame(BaseModel):
    """The last Frame forwarded to Yamcs."""

    utc: datetime
    station_id: str
    station_name: str


class Contact(BaseModel):
    """Which stations can hear BALKAN-2-SIM now, and the last Frame that reached Yamcs."""

    kind: Literal["contact"] = "contact"
    utc: datetime
    in_view: list[StationInView]
    via: str | None
    """The station Frames are forwarded through: the one with the spacecraft highest."""
    last_frame: LastFrame | None


class _FrameReceiver(asyncio.DatagramProtocol):
    def __init__(self, receive: Callable[[bytes], object]) -> None:
        self._receive = receive

    def datagram_received(self, data: bytes, addr: tuple[str | object, int]) -> None:
        self._receive(data)


def create_app(
    *,
    stations: Sequence[GroundStation],
    read_position: Callable[[], PositionReading | None],
    yamcs_link: FrameLink,
    frames_port: int | None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    position_every_s: float = POSITION_EVERY_S,
) -> FastAPI:
    """Build the emulator for `stations`, forwarding the Frames they hear to `yamcs_link`.

    It reads the true position from `read_position` every `position_every_s`, and listens for
    the Simulator's Frames on UDP `frames_port` (None: no listener, for tests that call it).
    """
    emulator = GroundStationEmulator(stations, yamcs_link.send)

    async def follow_the_spacecraft() -> None:
        while True:
            reading = await asyncio.to_thread(read_position)
            if reading is None:
                emulator.update_position(now(), None)
            else:
                emulator.update_position(reading.utc, reading.teme_km)
            await asyncio.sleep(position_every_s)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        yamcs_link.start()
        transport = None
        if frames_port is not None:
            transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: _FrameReceiver(lambda frame: emulator.receive(frame, now())),
                local_addr=("0.0.0.0", frames_port),
            )
        follower = asyncio.create_task(follow_the_spacecraft())
        try:
            yield
        finally:
            follower.cancel()
            with suppress(asyncio.CancelledError):
                await follower
            if transport is not None:
                transport.close()
            yamcs_link.stop()

    app = FastAPI(title="Thrax Ground Station Emulator", lifespan=lifespan)

    @app.get("/contact")
    def read_contact() -> Contact:
        """Return the stations that can hear the spacecraft now, and the last Frame forwarded."""
        current = now()
        in_view = emulator.in_view(current)
        last = emulator.last_forwarded
        return Contact(
            utc=current,
            in_view=[
                StationInView(
                    id=seen.station.id, name=seen.station.name, elevation_deg=seen.elevation_deg
                )
                for seen in in_view
            ],
            via=in_view[0].station.id if in_view else None,
            last_frame=LastFrame(
                utc=last.utc, station_id=last.station.id, station_name=last.station.name
            )
            if last
            else None,
        )

    return app


app = create_app(
    stations=load_station_catalogue(),
    read_position=SimulatorPosition(
        os.environ.get("THRAX_SIM_POSITION_URL", "http://sim:8001/position")
    ).read,
    yamcs_link=UdpFrameLink(
        os.environ.get("THRAX_YAMCS_HOST", "yamcs"),
        int(os.environ.get("THRAX_YAMCS_FRAMES_PORT", "10015")),
    ),
    frames_port=int(os.environ.get("THRAX_FRAMES_PORT", "10016")),
)
