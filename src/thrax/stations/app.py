"""HTTP interface of the Ground Station Emulator, and the UDP links it carries Frames on."""

import asyncio
import logging
import os
import random
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from typing import Literal, Protocol

from fastapi import FastAPI
from pydantic import BaseModel

from thrax.astro.link_budget import Transmitter
from thrax.ground_stations.catalogue import (
    GroundStation,
    MaintenanceWindow,
    load_station_catalogue,
)
from thrax.ground_stations.status import InMaintenance, station_status
from thrax.links.udp import UdpFrameLink
from thrax.spacecraft_model.figures import load_spacecraft_model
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


class Link(BaseModel):
    """A station in contact, its live link and the Frames it has heard this Pass."""

    station_id: str
    station_name: str
    elevation_deg: float
    azimuth_deg: float
    range_km: float
    range_rate_km_s: float
    """Negative while the spacecraft approaches."""
    doppler_shift_hz: float
    """Positive while the spacecraft approaches."""
    path_loss_db: float
    eb_n0_db: float
    link_margin_db: float
    frames_received: int
    frames_lost: int


class LastPassTotals(BaseModel):
    """A station's last Pass, kept from its LOS until its next AOS."""

    station_id: str
    los: datetime
    frames_received: int
    frames_lost: int


class LastFrame(BaseModel):
    """The last Frame forwarded to Yamcs, and the Prime station it came through."""

    utc: datetime
    station_id: str
    station_name: str


class StationStatusAnswer(BaseModel):
    """A station's Station status, with the maintenance window that is running, if any."""

    station_id: str
    status: Literal["online", "maintenance"]
    maintenance: MaintenanceWindow | None


class Contact(BaseModel):
    """The live link state: each station in contact, the Prime station, and recent totals."""

    kind: Literal["contact"] = "contact"
    utc: datetime
    links: list[Link]
    """Catalogue order."""
    prime: str | None
    last_passes: list[LastPassTotals]
    last_frame: LastFrame | None
    stations: list[StationStatusAnswer]
    """Every station, in catalogue order."""


def _status_answer(station: GroundStation, utc: datetime) -> StationStatusAnswer:
    status = station_status(station, utc)
    if isinstance(status, InMaintenance):
        return StationStatusAnswer(
            station_id=station.id, status="maintenance", maintenance=status.window
        )
    return StationStatusAnswer(station_id=station.id, status="online", maintenance=None)


class _FrameReceiver(asyncio.DatagramProtocol):
    def __init__(self, receive: Callable[[bytes], object]) -> None:
        self._receive = receive

    def datagram_received(self, data: bytes, addr: tuple[str | object, int]) -> None:
        self._receive(data)


def create_app(
    *,
    stations: Sequence[GroundStation],
    transmitter: Transmitter,
    draws: random.Random,
    read_position: Callable[[], PositionReading | None],
    yamcs_link: FrameLink,
    frames_port: int | None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    position_every_s: float = POSITION_EVERY_S,
) -> FastAPI:
    """Build the emulator for `stations`, forwarding the Frames they hear to `yamcs_link`.

    It reads the true position from `read_position` every `position_every_s`, and listens for
    the Simulator's Frames on UDP `frames_port` (None: no listener, for tests that call it).
    `draws` decides which Frames each station loses.
    """
    emulator = GroundStationEmulator(stations, transmitter, yamcs_link.send, draws)

    async def follow_the_spacecraft() -> None:
        while True:
            reading = await asyncio.to_thread(read_position)
            if reading is None:
                emulator.update_position(now(), None)
            else:
                emulator.update_position(reading.utc, reading.teme)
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
        """Return each live link, the Prime station, the last Frame, and every Station status."""
        current = now()
        prime = emulator.prime(current)
        last = emulator.last_forwarded
        return Contact(
            utc=current,
            links=[
                Link(
                    station_id=link.station.id,
                    station_name=link.station.name,
                    elevation_deg=link.look_angles.elevation_deg,
                    azimuth_deg=link.look_angles.azimuth_deg,
                    range_km=link.look_angles.range_km,
                    range_rate_km_s=link.range_rate_km_per_s,
                    doppler_shift_hz=link.doppler_shift_hz,
                    path_loss_db=link.budget.path_loss_db,
                    eb_n0_db=link.budget.eb_n0_db,
                    link_margin_db=link.budget.link_margin_db,
                    frames_received=link.frames_received,
                    frames_lost=link.frames_lost,
                )
                for link in emulator.links(current)
            ],
            prime=prime.id if prime else None,
            last_passes=[
                LastPassTotals(
                    station_id=last_pass.station.id,
                    los=last_pass.los,
                    frames_received=last_pass.frames_received,
                    frames_lost=last_pass.frames_lost,
                )
                for last_pass in emulator.last_passes()
            ],
            last_frame=LastFrame(
                utc=last.utc, station_id=last.station.id, station_name=last.station.name
            )
            if last
            else None,
            stations=[_status_answer(station, current) for station in stations],
        )

    return app


app = create_app(
    stations=load_station_catalogue(),
    transmitter=load_spacecraft_model().radio.transmitter(),
    draws=random.Random(),  # seeded from the system
    read_position=SimulatorPosition(
        os.environ.get("THRAX_SIM_POSITION_URL", "http://sim:8001/position")
    ).read,
    yamcs_link=UdpFrameLink(
        os.environ.get("THRAX_YAMCS_HOST", "yamcs"),
        int(os.environ.get("THRAX_YAMCS_FRAMES_PORT", "10015")),
    ),
    frames_port=int(os.environ.get("THRAX_FRAMES_PORT", "10016")),
)
