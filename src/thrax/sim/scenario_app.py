"""HTTP interface of a Scenario run's Simulator: its flight, its clock and the Instructor channel.

It is the Simulator's code in its Scenario form. It holds no flight until `ops` loads a run over
the Instructor channel, under `/instructor/`, which Caddy never routes, so only `ops` reaches it
inside the Docker network. Nothing is saved to disk: a restart loses the run, and `ops` sees it
idle. The Live Simulator mounts none of this.
"""

import asyncio
import logging
import math
import os
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from thrax.links.udp import UdpFrameLink
from thrax.sim.app import TRANSMIT_EVERY, CommandReceiver, NoOrbitData, Position
from thrax.sim.attitude import AttitudeState
from thrax.sim.clock_state import LIVE_MISSION_START
from thrax.sim.downlink import Downlink, FrameLink
from thrax.sim.flight import onboard_software_from, spacecraft_from
from thrax.sim.housekeeping import HeaterMode, OnboardMode, SafeReason
from thrax.sim.onboard.adcs import AdcsMode
from thrax.sim.onboard.software import OnboardSoftware, SoftwareState
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import PowerFigures
from thrax.sim.scenario_clock import PassWindow, ScenarioClock
from thrax.sim.spacecraft import Spacecraft
from thrax.sim.thermal import Temperatures
from thrax.sim.true_position import RecordedOrbit
from thrax.spacecraft_model.figures import SpacecraftModel, load_spacecraft_model

# How often a paused clock is looked at again for a resume.
PAUSED_RECHECK_S = 0.2

logger = logging.getLogger(__name__)


class StartState(BaseModel):
    """Where a run begins, as `ops` loads it from the Scenario file or the Live Mission."""

    epoch: AwareDatetime
    element_set: dict
    """An OMM element set, as Flight Dynamics stores it."""
    state_of_charge_pct: Annotated[float, Field(ge=0, le=100)]
    mode: Literal["NOMINAL", "SAFE"]
    adcs_mode: Literal["DETUMBLE", "SUN", "NADIR"]
    heater: Literal["AUTO", "OFF"]


class ClockChange(BaseModel):
    """The Instructor's clock setting: a speed, and whether the clock is paused."""

    speed: Literal[1, 10, 60]
    paused: bool


class Window(BaseModel):
    """One predicted Pass, from AOS to LOS on the Scenario clock."""

    aos: AwareDatetime
    los: AwareDatetime


class IdleClock(BaseModel):
    """No run is loaded."""

    mode: Literal["idle"] = "idle"


class ScenarioClockReading(BaseModel):
    """One reading of a run's Sim Clock, with the speed chosen and the speed in force."""

    utc: str
    day_of_year: int
    mode: Literal["scenario"] = "scenario"
    speed: int
    speed_in_force: int
    paused: bool
    held: bool


@dataclass
class _Run:
    clock: ScenarioClock
    spacecraft: Spacecraft
    onboard_software: OnboardSoftware
    downlink: Downlink
    transmitting: asyncio.Task


def start_state(start: StartState, model: SpacecraftModel) -> OnboardState:
    """Return the onboard state a run begins in: at rest, the battery at its State of charge."""
    epoch = start.epoch.astimezone(UTC)
    mode = OnboardMode[start.mode]
    return OnboardState(
        energy_wh=PowerFigures.from_model(model.power).battery_capacity_wh
        * start.state_of_charge_pct
        / 100,
        at=epoch,
        frames_sent=0,
        packets_sent=0,
        software=SoftwareState(
            mode=mode,
            safe_reason=SafeReason.COMMANDED if mode is OnboardMode.SAFE else SafeReason.NONE,
            safe_since=epoch if mode is OnboardMode.SAFE else None,
            last_valid_command=epoch,
            clock_set_at=epoch,
            adcs_mode=AdcsMode[start.adcs_mode],
            heater_mode=HeaterMode[start.heater],
        ),
        attitude=AttitudeState(),
        temperatures=Temperatures.all_at(model.thermal.starting_temperature_c.value),
    )


async def _transmit_on_scenario_ticks(
    clock: ScenarioClock, downlink: Downlink, interval: timedelta
) -> None:
    """Send the Frames of each whole `interval` of Scenario time, at whatever speed is in force."""
    step = interval.total_seconds()
    while True:
        now = clock.now()
        tick = datetime.fromtimestamp((math.floor(now.timestamp() / step) + 1) * step, UTC)
        wait = clock.real_seconds_until(tick)
        await asyncio.sleep(PAUSED_RECHECK_S if wait is None else wait)
        # A pause or a slower speed may have come in during the sleep: wait again for the tick.
        if clock.now() >= tick - timedelta(milliseconds=1):
            downlink.transmit(tick)


def create_scenario_app(
    *,
    now: Callable[[], datetime],
    frame_link: FrameLink | None = None,
    commands_port: int | None = None,
    spacecraft_model: SpacecraftModel | None = None,
    transmit_every: timedelta = TRANSMIT_EVERY,
) -> FastAPI:
    """Build an idle Scenario Simulator, reading real UTC from `now`.

    Once loaded, it sends one Frame on each whole `transmit_every` of Scenario time through
    `frame_link`, and hands each Command Frame that arrives on UDP `commands_port` to the run's
    Onboard Software.
    """
    model = spacecraft_model or load_spacecraft_model()
    run: _Run | None = None

    def end_run() -> None:
        nonlocal run
        if run is not None:
            run.transmitting.cancel()
            run = None

    def receive(frame: bytes) -> None:
        if run is not None:
            run.onboard_software.receive(frame, run.clock.now())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        if frame_link:
            frame_link.start()
        uplink = None
        if commands_port is not None:
            uplink, _receiver = await asyncio.get_running_loop().create_datagram_endpoint(
                lambda: CommandReceiver(receive), local_addr=("0.0.0.0", commands_port)
            )
        try:
            yield
        finally:
            transmitting = run.transmitting if run else None
            end_run()
            if transmitting is not None:
                with suppress(asyncio.CancelledError):
                    await transmitting
            if uplink is not None:
                uplink.close()
            if frame_link:
                frame_link.stop()

    app = FastAPI(title="Thrax Scenario Simulator", lifespan=lifespan)

    def loaded() -> _Run:
        if run is None:
            raise HTTPException(409, "No run is loaded")
        return run

    @app.get("/clock")
    def read_clock() -> ScenarioClockReading | IdleClock:
        """Return the run's Sim Clock, or idle between runs."""
        if run is None:
            return IdleClock()
        setting = run.clock.reading()
        return ScenarioClockReading(
            utc=setting.utc.isoformat(timespec="milliseconds"),
            day_of_year=setting.utc.timetuple().tm_yday,
            speed=setting.speed,
            speed_in_force=setting.speed_in_force,
            paused=setting.paused,
            held=setting.held,
        )

    @app.get("/position")
    def read_position() -> Position | NoOrbitData:
        """Return the run's true position now; only the Scenario's Ground Station Emulator asks."""
        if run is None:
            return NoOrbitData(utc=now())
        current = run.clock.now()
        true_state = run.spacecraft.true_state(current)
        if true_state is None:
            return NoOrbitData(utc=current)
        position, velocity = true_state.position_km, true_state.velocity_km_per_s
        return Position(
            utc=current,
            teme_km=(position.x, position.y, position.z),
            teme_km_per_s=(velocity.x, velocity.y, velocity.z),
        )

    @app.post("/instructor/load", status_code=204)
    async def load(start: StartState) -> None:
        """Replace any run with a fresh flight from `start`, its clock at the epoch at 1x."""
        nonlocal run
        end_run()
        state = start_state(start, model)
        clock = ScenarioClock(state.at, real_now=now)
        spacecraft = spacecraft_from(state, model, RecordedOrbit(start.element_set))
        onboard_software = onboard_software_from(
            state,
            model,
            live_mission_start=datetime.combine(LIVE_MISSION_START, datetime.min.time(), UTC),
        )
        downlink = Downlink(
            spacecraft, onboard_software, frame_link.send if frame_link else lambda _: None
        )
        run = _Run(
            clock=clock,
            spacecraft=spacecraft,
            onboard_software=onboard_software,
            downlink=downlink,
            transmitting=asyncio.create_task(
                _transmit_on_scenario_ticks(clock, downlink, transmit_every)
            ),
        )
        logger.info("Loaded a run at %s", state.at.isoformat())

    @app.put("/instructor/clock", status_code=204)
    def set_clock(change: ClockChange) -> None:
        """Pause, resume or change the run's speed from now on."""
        loaded().clock.set(speed=change.speed, paused=change.paused)

    @app.put("/instructor/windows", status_code=204)
    def set_windows(windows: list[Window]) -> None:
        """Hold the run's clock at 1x through each predicted Pass."""
        loaded().clock.set_windows(
            PassWindow(aos=window.aos.astimezone(UTC), los=window.los.astimezone(UTC))
            for window in windows
        )

    @app.post("/instructor/end", status_code=204)
    def end() -> None:
        """End the run; the Simulator goes idle and sends nothing until the next load."""
        end_run()
        logger.info("The run ended")

    return app


app = create_scenario_app(
    now=lambda: datetime.now(UTC),
    # The Scenario's Ground Station Emulator, which forwards what a station hears to Yamcs.
    frame_link=UdpFrameLink(
        os.environ.get("THRAX_FRAMES_HOST", "scenario-stations"),
        int(os.environ.get("THRAX_FRAMES_PORT", "10016")),
    ),
    commands_port=int(os.environ.get("THRAX_COMMANDS_PORT", "10020")),
)
