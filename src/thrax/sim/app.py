"""HTTP interface of the Simulator: one app for each spacecraft it flies."""

import asyncio
import logging
import math
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from thrax.element_sets.store import BALKAN_2_CATALOGUE_NUMBER, ElementSetStore
from thrax.fleet.hosting import fleet_app
from thrax.fleet.registry import FleetFile, FleetSpacecraft
from thrax.links.udp import SBAND_WAIT_FOR_ROOM_S, UdpFrameLink
from thrax.sim.attitude import tumbling
from thrax.sim.catch_up import catch_up, wake
from thrax.sim.ccsds import SPACECRAFT_ID
from thrax.sim.clock import SimClock
from thrax.sim.clock_state import ClockStateStore
from thrax.sim.downlink import Downlink, FrameLink, send_paced
from thrax.sim.flight import commissioned, onboard_software_from, spacecraft_from
from thrax.sim.onboard_state import OnboardStateStore
from thrax.sim.power import PowerFigures
from thrax.sim.thermal import Temperatures
from thrax.sim.true_position import TruePosition
from thrax.spacecraft_model.figures import SpacecraftModel, load_spacecraft_model

SAVE_EVERY = timedelta(seconds=60)
TRANSMIT_EVERY = timedelta(seconds=1)

logger = logging.getLogger(__name__)


class ClockReading(BaseModel):
    """One reading of the Sim Clock."""

    utc: str
    day_of_year: int
    mode: Literal["live"]


class Position(BaseModel):
    """The spacecraft's true position and velocity at a Sim Clock time, in the TEME frame."""

    kind: Literal["position"] = "position"
    utc: datetime
    teme_km: tuple[float, float, float]
    teme_km_per_s: tuple[float, float, float]
    imager_axis_teme: tuple[float, float, float]
    """Where -Z, the imager's and the S-band patch's axis, points, as a unit vector."""


class NoOrbitData(BaseModel):
    """There is no element set yet, so there is no position."""

    kind: Literal["no_orbit_data"] = "no_orbit_data"
    utc: datetime


class CommandReceiver(asyncio.DatagramProtocol):
    """Hands each UDP datagram, one Command Frame, to `receive`."""

    def __init__(self, receive: Callable[[bytes], object]) -> None:
        self._receive = receive

    def datagram_received(self, data: bytes, addr: tuple[str | object, int]) -> None:
        """Hand the Frame on; where it came from doesn't matter."""
        self._receive(data)


def create_app(
    *,
    state_folder: Path,
    orbit_data_folder: Path,
    now: Callable[[], datetime],
    frame_link: FrameLink | None = None,
    sband_link: FrameLink | None = None,
    commands_port: int | None = None,
    spacecraft_model: SpacecraftModel | None = None,
    save_every: timedelta = SAVE_EVERY,
    transmit_every: timedelta = TRANSMIT_EVERY,
    catalogue_number: int = BALKAN_2_CATALOGUE_NUMBER,
    spacecraft_id: int = SPACECRAFT_ID,
    added_at: datetime | None = None,
    has_imager: bool = True,
) -> FastAPI:
    """Build one spacecraft's Simulator, with its state in `state_folder` and time from `now`.

    It flies `catalogue_number`'s newest element set in `orbit_data_folder`, which it only reads.
    On start it reads the saved state, carries the clock on at the current time and works the
    battery forward through the time it was off, as it does again whenever the computer has slept.
    While running it sends one Frame on each whole `transmit_every` through `frame_link` (none: the
    Frames go nowhere) and S-band's through `sband_link`, hands each Command Frame that arrives on
    UDP `commands_port` to the Onboard Software (none: no listener), and saves the state every
    `save_every` and once more on shutdown.

    Its Frames carry `spacecraft_id`, and it drops a Command Frame for another. A spacecraft
    `added_at` a time starts commissioned, its mission counted from that day; without one, a first
    start is BALKAN-2-SIM's, tumbling after separation. Without `has_imager` it refuses the imager
    Commands.
    """
    clock = SimClock(utc_now=now)
    store = ClockStateStore(state_folder)
    onboard_store = OnboardStateStore(state_folder)
    model = spacecraft_model or load_spacecraft_model()
    figures = PowerFigures.from_model(model.power)
    first_rate = math.radians(model.attitude.first_start_rate_deg_per_s.value)
    if added_at is not None:
        onboard_store.start_with(commissioned(model, clock.now()))
    spacecraft = spacecraft_from(
        onboard_store.load_or_start_full(
            clock.now(),
            full_energy_wh=figures.battery_capacity_wh,
            first_attitude=tumbling(first_rate),
            first_temperatures=Temperatures.all_at(model.thermal.starting_temperature_c.value),
        ),
        model,
        TruePosition(ElementSetStore(orbit_data_folder, catalogue_number)),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        now = clock.now()
        saved = (
            store.load_or_start_fresh(now)
            if added_at is None
            else store.load_or_start_fresh(now, started_on=added_at.date())
        )
        logger.info("Live Mission resumes; the clock was last saved %s ago", now - saved.saved_at)
        state = replace(saved, saved_at=now)
        store.save(state)
        onboard_software = onboard_software_from(
            spacecraft.state,
            model,
            live_mission_start=datetime.combine(saved.live_mission_start, time(), tzinfo=UTC),
            spacecraft_id=spacecraft_id,
            has_imager=has_imager,
        )

        def wake_at(moment: datetime) -> None:
            asleep_since = spacecraft.state.at
            if wake(spacecraft, onboard_software, moment):
                logger.info(
                    "Caught up with %s asleep; ADCS in %s",
                    moment - asleep_since,
                    onboard_software.state.adcs_mode.name,
                )

        def save_onboard_state() -> None:
            moment = clock.now()
            wake_at(moment)
            spacecraft.advance_to(moment)
            onboard_store.save(replace(spacecraft.state, software=onboard_software.state))

        catch_up(spacecraft, onboard_software, now)
        save_onboard_state()
        logger.info(
            "After catching up: battery at %.1f%%, %s, ADCS in %s",
            spacecraft.power_readings().state_of_charge_pct,
            onboard_software.state.mode.name,
            onboard_software.state.adcs_mode.name,
        )
        downlink = Downlink(
            spacecraft,
            onboard_software,
            frame_link.send if frame_link else lambda _: None,
            spacecraft_id=spacecraft_id,
        )

        # The S-band sends still spreading their Frames across a second.
        pacing: set[asyncio.Task] = set()

        async def transmit_every_tick() -> None:
            interval = transmit_every.total_seconds()
            while True:
                await asyncio.sleep(interval - clock.now().timestamp() % interval)
                # The sleep ends a little after the tick; the packet is stamped with the tick.
                tick = datetime.fromtimestamp(
                    round(clock.now().timestamp() / interval) * interval, UTC
                )
                wake_at(tick)
                downlink.transmit(tick)
                if sband_link and downlink.sband_frames:
                    pacing.add(
                        asyncio.create_task(send_paced(downlink.sband_frames, sband_link.send))
                    )
                    pacing.difference_update({task for task in pacing if task.done()})

        async def save_periodically() -> None:
            while True:
                await asyncio.sleep(save_every.total_seconds())
                try:
                    store.save(replace(state, saved_at=clock.now()))
                    save_onboard_state()
                except OSError:
                    # The clock still runs; keep trying, a later save may succeed.
                    logger.exception("Couldn't save the Simulator's state")

        if frame_link:
            frame_link.start()
        if sband_link:
            sband_link.start()
        uplink = None
        if commands_port is not None:
            uplink, _receiver = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: CommandReceiver(lambda frame: onboard_software.receive(frame, clock.now())),
                local_addr=("0.0.0.0", commands_port),
            )
        tasks = [
            asyncio.create_task(save_periodically()),
            asyncio.create_task(transmit_every_tick()),
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
            if uplink is not None:
                uplink.close()
            if frame_link:
                frame_link.stop()
            if sband_link:
                sband_link.stop()
            store.save(replace(state, saved_at=clock.now()))
            save_onboard_state()

    app = FastAPI(title="Thrax Simulator", lifespan=lifespan)

    @app.get("/clock")
    def read_clock() -> ClockReading:
        """Return the current Sim Clock time."""
        current = clock.now()
        return ClockReading(
            utc=current.isoformat(timespec="milliseconds"),
            day_of_year=current.timetuple().tm_yday,
            mode="live",
        )

    @app.get("/position")
    def read_position() -> Position | NoOrbitData:
        """Return the true position and velocity now; only the Ground Station Emulator asks."""
        current = clock.now()
        true_state = spacecraft.true_state(current)
        if true_state is None:
            return NoOrbitData(utc=current)
        position, velocity = true_state.position_km, true_state.velocity_km_per_s
        return Position(
            utc=current,
            teme_km=(position.x, position.y, position.z),
            teme_km_per_s=(velocity.x, velocity.y, velocity.z),
            imager_axis_teme=spacecraft.imager_axis(),
        )

    return app


def fly(spacecraft: FleetSpacecraft) -> FastAPI:
    """Build the Simulator of one spacecraft of the fleet, on its own ports and state folder."""
    state_folder = spacecraft.folder_in(
        Path(os.environ.get("THRAX_SIM_STATE", "/var/lib/thrax/sim-state"))
    )
    state_folder.mkdir(exist_ok=True)
    stations = os.environ.get("THRAX_FRAMES_HOST", "stations")
    return create_app(
        state_folder=state_folder,
        orbit_data_folder=ORBIT_DATA,
        now=lambda: datetime.now(UTC),
        # The Ground Station Emulator, which forwards the Frames a station hears to Yamcs.
        frame_link=UdpFrameLink(stations, spacecraft.ports.stations_frames),
        # S-band's Frames, the File Downlink's, to the same emulator on a stream of their own.
        sband_link=UdpFrameLink(
            stations, spacecraft.ports.stations_sband, wait_for_room_s=SBAND_WAIT_FOR_ROOM_S
        ),
        # Command Frames from the Ground Station Emulator's uplink station.
        commands_port=spacecraft.ports.simulator_commands,
        spacecraft_model=load_spacecraft_model(spacecraft.model),
        catalogue_number=spacecraft.norad_id,
        spacecraft_id=spacecraft.spacecraft_id,
        has_imager=spacecraft.has_imager,
        added_at=None if spacecraft.slot == 0 else spacecraft.added_at,
    )


ORBIT_DATA = Path(os.environ.get("THRAX_ORBIT_DATA", "/var/lib/thrax/orbit-data"))
app = fleet_app(title="Thrax Simulator", read_fleet=FleetFile(ORBIT_DATA).read, build=fly)
