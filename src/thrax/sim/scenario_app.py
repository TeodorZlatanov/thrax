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

from thrax.links.udp import SBAND_WAIT_FOR_ROOM_S, UdpFrameLink
from thrax.sim.app import TRANSMIT_EVERY, CommandReceiver, NoOrbitData, Position
from thrax.sim.attitude import AttitudeState
from thrax.sim.clock_state import LIVE_MISSION_START
from thrax.sim.downlink import Downlink, FrameLink, send_paced
from thrax.sim.faults import ClockJump, FaultEffects, FaultSettings, ScheduledFault, in_force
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
    first_transaction: Annotated[int, Field(ge=1, lt=1 << 31)] = 1
    """The run's first File Downlink's CFDP transaction number: `ops` gives each run a block."""


class ClockChange(BaseModel):
    """The Instructor's clock setting: a speed, and whether the clock is paused."""

    speed: Literal[1, 10, 60]
    paused: bool


class Window(BaseModel):
    """One predicted Pass, from AOS to LOS on the Scenario clock."""

    aos: AwareDatetime
    los: AwareDatetime


class InjectedFault(BaseModel):
    """A Fault to bring in now, with the id `ops` keeps it by."""

    id: int
    fault: FaultSettings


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


class RunFaults:
    """A run's Fault schedule, brought into its physics at each onset and clearing, exactly."""

    def __init__(self, spacecraft: Spacecraft, onboard_software: OnboardSoftware) -> None:
        """Change `spacecraft`'s physics, and the onboard clock, as the schedule says."""
        self._spacecraft = spacecraft
        self._onboard_software = onboard_software
        self._faults: dict[int, ScheduledFault] = {}
        self._applied = FaultEffects()
        self._jumped: set[int] = set()
        """The clock jumps already made: each happens once, at its onset."""

    def schedule(self, faults: list[ScheduledFault]) -> None:
        """Replace the schedule; what is already in force is worked out again at the next tick."""
        self._faults = {each.id: each for each in faults}

    def add(self, fault: ScheduledFault) -> None:
        """Add one Fault, such as an injected one."""
        self._faults[fault.id] = fault

    def clear(self, fault_id: int, at: datetime) -> ScheduledFault:
        """Clear a Fault from `at` on; raises KeyError for one the run doesn't have."""
        cleared = self._faults[fault_id].model_copy(update={"cleared_at": at})
        self._faults[fault_id] = cleared
        return cleared

    @property
    def effects(self) -> FaultEffects:
        """What the Faults in force change, as of the last tick."""
        return self._applied

    def listed(self) -> list[ScheduledFault]:
        """Return every Fault of the run, by onset."""
        return sorted(self._faults.values(), key=lambda each: (each.onset, each.id))

    def bring_in(self, up_to: datetime) -> None:
        """Change the physics at each onset or clearing up to `up_to`, advancing to it first."""
        since = self._spacecraft.state.at
        changes = sorted(
            {
                at
                for each in self._faults.values()
                for at in (each.onset, each.cleared_at)
                if at is not None and since < at <= up_to
            }
        )
        for at in [since, *changes]:
            physics = in_force(self._faults.values(), at)
            if physics != self._applied:
                self._spacecraft.advance_to(at)
                self._spacecraft.take_faults(physics)
                self._applied = physics
            for fault_id, each in self._faults.items():
                if (
                    isinstance(each.fault, ClockJump)
                    and fault_id not in self._jumped
                    and each.onset <= at
                ):
                    self._onboard_software.jump_clock(at, each.fault.minutes * 60)
                    self._jumped.add(fault_id)


@dataclass
class _Run:
    clock: ScenarioClock
    spacecraft: Spacecraft
    onboard_software: OnboardSoftware
    downlink: Downlink
    faults: RunFaults
    transmitting: asyncio.Task | None = None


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
            next_transaction=start.first_transaction,
        ),
        attitude=AttitudeState(),
        temperatures=Temperatures.all_at(model.thermal.starting_temperature_c.value),
    )


async def _transmit_on_scenario_ticks(
    clock: ScenarioClock,
    downlink: Downlink,
    faults: RunFaults,
    interval: timedelta,
    send_sband: Callable[[bytes], object] | None,
) -> None:
    """Send the Frames of each whole `interval` of Scenario time, at whatever speed is in force.

    The Faults due by each tick come in before its Frames, at their own times. S-band's Frames go
    through `send_sband`, spread across the second.
    """
    # The S-band sends still spreading their Frames across a second.
    pacing: set[asyncio.Task] = set()
    step = timedelta(seconds=interval.total_seconds())
    start = clock.now()
    tick = datetime.fromtimestamp(
        (math.floor(start.timestamp() / step.total_seconds()) + 1) * step.total_seconds(), UTC
    )
    while True:
        wait = clock.real_seconds_until(tick)
        if wait is None:
            await asyncio.sleep(PAUSED_RECHECK_S)
            continue
        if wait > 0:
            # A pause or a slower speed may come in during the sleep: look at the tick again.
            await asyncio.sleep(wait)
            continue
        # Every tick is sent in turn, even when a late wake-up finds several due at 60x.
        faults.bring_in(tick)
        # Faster than 1x no station is in contact, so S-band's Frames needn't be built.
        downlink.transmit(tick, sband_heard=clock.reading().speed_in_force <= 1)
        if send_sband and downlink.sband_frames:
            pacing.add(asyncio.create_task(send_paced(downlink.sband_frames, send_sband)))
            pacing.difference_update({task for task in pacing if task.done()})
        tick += step
        await asyncio.sleep(0)


def create_scenario_app(
    *,
    now: Callable[[], datetime],
    frame_link: FrameLink | None = None,
    sband_link: FrameLink | None = None,
    commands_port: int | None = None,
    spacecraft_model: SpacecraftModel | None = None,
    transmit_every: timedelta = TRANSMIT_EVERY,
) -> FastAPI:
    """Build an idle Scenario Simulator, reading real UTC from `now`.

    Once loaded, it sends one Frame on each whole `transmit_every` of Scenario time through
    `frame_link`, S-band's through `sband_link`, and hands each Command Frame that arrives on
    UDP `commands_port` to the run's Onboard Software.
    """
    model = spacecraft_model or load_spacecraft_model()
    run: _Run | None = None

    def end_run() -> None:
        nonlocal run
        if run is not None:
            if run.transmitting is not None:
                run.transmitting.cancel()
            run = None

    def receive(frame: bytes) -> None:
        if run is not None and not run.faults.effects.receiver_failed:
            run.onboard_software.receive(frame, run.clock.now())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        if frame_link:
            frame_link.start()
        if sband_link:
            sband_link.start()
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
            if sband_link:
                sband_link.stop()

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
            imager_axis_teme=run.spacecraft.imager_axis(),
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
        faults = RunFaults(spacecraft, onboard_software)

        def send(frame: bytes) -> object:
            # A failed transmitter drops what the Onboard Software sends, counted as sent.
            if frame_link is None or faults.effects.transmitter_failed:
                return None
            return frame_link.send(frame)

        downlink = Downlink(spacecraft, onboard_software, send)
        run = _Run(
            clock=clock,
            spacecraft=spacecraft,
            onboard_software=onboard_software,
            downlink=downlink,
            faults=faults,
        )
        run.transmitting = asyncio.create_task(
            _transmit_on_scenario_ticks(
                clock, downlink, faults, transmit_every, sband_link.send if sband_link else None
            )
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

    @app.put("/instructor/faults", status_code=204)
    def schedule_faults(faults: list[ScheduledFault]) -> None:
        """Replace the run's Fault schedule; each comes in at its onset on the run's clock."""
        loaded().faults.schedule(faults)

    @app.post("/instructor/faults", status_code=201)
    def inject_fault(injected: InjectedFault) -> ScheduledFault:
        """Bring a Fault in now: it acts from the next tick."""
        current = loaded()
        fault = ScheduledFault(id=injected.id, fault=injected.fault, onset=current.clock.now())
        current.faults.add(fault)
        return fault

    @app.delete("/instructor/faults/{fault_id}")
    def clear_fault(fault_id: int) -> ScheduledFault:
        """End a Fault now; the physics recovers from the next tick on its own."""
        current = loaded()
        try:
            return current.faults.clear(fault_id, current.clock.now())
        except KeyError:
            raise HTTPException(404, f"The run has no Fault {fault_id}") from None

    @app.get("/instructor/faults")
    def list_faults() -> list[ScheduledFault]:
        """Return the run's Faults, scheduled, in force and cleared, by onset."""
        return loaded().faults.listed()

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
    # S-band's Frames, the File Downlink's, to the same emulator on a stream of their own.
    sband_link=UdpFrameLink(
        os.environ.get("THRAX_FRAMES_HOST", "scenario-stations"),
        int(os.environ.get("THRAX_SBAND_FRAMES_PORT", "10034")),
        wait_for_room_s=SBAND_WAIT_FOR_ROOM_S,
    ),
    commands_port=int(os.environ.get("THRAX_COMMANDS_PORT", "10020")),
)
