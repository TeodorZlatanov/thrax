"""HTTP interface of the Simulator."""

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

from thrax.element_sets.store import ElementSetStore
from thrax.links.udp import UdpFrameLink
from thrax.sim.attitude import AttitudeFigures, adcs_figures, tumbling
from thrax.sim.catch_up import catch_up
from thrax.sim.clock import SimClock
from thrax.sim.clock_state import ClockStateStore
from thrax.sim.downlink import Downlink, FrameLink
from thrax.sim.onboard.software import OnboardSoftware, SafeModeFigures, ThermostatFigures
from thrax.sim.onboard_state import OnboardStateStore
from thrax.sim.power import PowerFigures
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.thermal import Temperatures, ThermalFigures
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
    """BALKAN-2-SIM's true position and velocity at a Sim Clock time, in the TEME frame."""

    kind: Literal["position"] = "position"
    utc: datetime
    teme_km: tuple[float, float, float]
    teme_km_per_s: tuple[float, float, float]


class NoOrbitData(BaseModel):
    """There is no element set yet, so there is no position."""

    kind: Literal["no_orbit_data"] = "no_orbit_data"
    utc: datetime


class _CommandReceiver(asyncio.DatagramProtocol):
    def __init__(self, receive: Callable[[bytes], object]) -> None:
        self._receive = receive

    def datagram_received(self, data: bytes, addr: tuple[str | object, int]) -> None:
        self._receive(data)


def create_app(
    *,
    state_folder: Path,
    orbit_data_folder: Path,
    now: Callable[[], datetime],
    frame_link: FrameLink | None = None,
    commands_port: int | None = None,
    spacecraft_model: SpacecraftModel | None = None,
    save_every: timedelta = SAVE_EVERY,
    transmit_every: timedelta = TRANSMIT_EVERY,
) -> FastAPI:
    """Build the Simulator, keeping its state in `state_folder` and reading time from `now`.

    It flies the newest element set in `orbit_data_folder`, which it only reads. On start it
    reads the saved state, carries the clock on at the current time and works the battery forward
    through the time it was off. While running it sends one Frame on each whole `transmit_every`
    through `frame_link` (none: the Frames go nowhere), hands each Command Frame that arrives on
    UDP `commands_port` to the Onboard Software (none: no listener), and saves the state every
    `save_every` and once more on shutdown.
    """
    clock = SimClock(utc_now=now)
    store = ClockStateStore(state_folder)
    onboard_store = OnboardStateStore(state_folder)
    model = spacecraft_model or load_spacecraft_model()
    figures = PowerFigures.from_model(model.power)
    first_rate = math.radians(model.attitude.first_start_rate_deg_per_s.value)
    spacecraft = Spacecraft(
        onboard_store.load_or_start_full(
            clock.now(),
            full_energy_wh=figures.battery_capacity_wh,
            first_attitude=tumbling(first_rate),
            first_temperatures=Temperatures.all_at(model.thermal.starting_temperature_c.value),
        ),
        figures=figures,
        attitude=AttitudeFigures.from_model(model.attitude),
        thermal=ThermalFigures.from_model(model.thermal),
        true_position=TruePosition(ElementSetStore(orbit_data_folder)),
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        now = clock.now()
        saved = store.load_or_start_fresh(now)
        logger.info("Live Mission resumes; the clock was last saved %s ago", now - saved.saved_at)
        state = replace(saved, saved_at=now)
        store.save(state)
        onboard_software = OnboardSoftware(
            live_mission_start=datetime.combine(saved.live_mission_start, time(), tzinfo=UTC),
            transmit_power_dbm=model.radio.transmit_power_dbm.value,
            safe_mode=SafeModeFigures(
                low_state_of_charge_pct=model.safe_mode.low_state_of_charge_pct.value,
                watchdog=timedelta(hours=model.safe_mode.watchdog_hours.value),
            ),
            clock_drift_s_per_day=model.onboard_clock.drift_s_per_day.value,
            adcs=adcs_figures(model.attitude),
            thermostat=ThermostatFigures(
                on_below_c=model.thermal.heater_on_below_c.value,
                off_above_c=model.thermal.heater_off_above_c.value,
            ),
            state=spacecraft.state.software,
        )

        def save_onboard_state() -> None:
            spacecraft.advance_to(clock.now())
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
            spacecraft, onboard_software, frame_link.send if frame_link else lambda _: None
        )

        async def transmit_every_tick() -> None:
            interval = transmit_every.total_seconds()
            while True:
                await asyncio.sleep(interval - clock.now().timestamp() % interval)
                # The sleep ends a little after the tick; the packet is stamped with the tick.
                tick = round(clock.now().timestamp() / interval) * interval
                downlink.transmit(datetime.fromtimestamp(tick, UTC))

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
        uplink = None
        if commands_port is not None:
            uplink, _receiver = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: _CommandReceiver(
                    lambda frame: onboard_software.receive(frame, clock.now())
                ),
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
        )

    return app


app = create_app(
    state_folder=Path(os.environ.get("THRAX_SIM_STATE", "/var/lib/thrax/sim-state")),
    orbit_data_folder=Path(os.environ.get("THRAX_ORBIT_DATA", "/var/lib/thrax/orbit-data")),
    now=lambda: datetime.now(UTC),
    # The Ground Station Emulator, which forwards the Frames a station hears to Yamcs.
    frame_link=UdpFrameLink(
        os.environ.get("THRAX_FRAMES_HOST", "stations"),
        int(os.environ.get("THRAX_FRAMES_PORT", "10016")),
    ),
    # Command Frames from the Ground Station Emulator's uplink station.
    commands_port=int(os.environ.get("THRAX_COMMANDS_PORT", "10020")),
)
