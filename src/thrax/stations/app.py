"""HTTP interface of the Ground Station Emulator, and the UDP links it carries Frames on."""

import asyncio
import logging
import os
import random
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal, Protocol

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from thrax.astro.link_budget import Transmitter
from thrax.ground_stations.catalogue import (
    GroundStation,
    MaintenanceWindow,
    load_station_catalogue,
)
from thrax.ground_stations.status import InMaintenance, station_status
from thrax.links.udp import SBAND_WAIT_FOR_ROOM_S, UdpFrameLink
from thrax.spacecraft_model.figures import load_spacecraft_model
from thrax.stations.emulator import GroundStationEmulator, SbandRadio, UplinkRadio
from thrax.stations.outages import ScheduledOutage, StationOutage
from thrax.stations.pass_log import MOST_PASSES, LoggedPass, PassLog
from thrax.stations.scenario_time import ScenarioTime
from thrax.stations.simulator_position import PositionReading, SimulatorPosition

POSITION_EVERY_S = 1.0

logger = logging.getLogger(__name__)


class FrameLink(Protocol):
    """Where forwarded Frames go: Yamcs or the Simulator, or a fake in tests."""

    def start(self) -> None:
        """Get ready to send."""

    def stop(self) -> None:
        """Stop sending and let go of resources."""

    def send(self, frame: bytes) -> bool:
        """Send one Frame; return whether it left."""
        ...


class UplinkAnswer(BaseModel):
    """A station that can transmit: its uplink budget and the Command Frames it sent this Pass."""

    eb_n0_db: float
    link_margin_db: float
    command_frames_sent: int


class SbandAnswer(BaseModel):
    """An S-band station's S-band link in contact, and the S-band Frames it heard this Pass."""

    eb_n0_db: float
    link_margin_db: float
    frames_received: int
    frames_lost: int
    no_sband: Literal["transmitter-off", "below-margin"] | None
    """Why no S-band comes down, or None while it does."""


class Link(BaseModel):
    """A station in contact, its live link and the Frames it has heard this Pass."""

    station_id: str
    station_name: str
    aos: datetime
    """This Pass's first position above the mask, as the pass log will record it."""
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
    uplink: UplinkAnswer | None
    """None for a receive-only station."""
    sband: SbandAnswer | None
    """None for a station that can't receive S-band."""


class LastPassTotals(BaseModel):
    """A station's last Pass, kept from its LOS until its next AOS."""

    station_id: str
    los: datetime
    frames_received: int
    frames_lost: int
    command_frames_sent: int


class LastFrame(BaseModel):
    """The last Frame forwarded to Yamcs, and the Prime station it came through."""

    utc: datetime
    station_id: str
    station_name: str


class StationStatusAnswer(BaseModel):
    """A station's Station status, with the maintenance window that is running, if any."""

    station_id: str
    status: Literal["online", "maintenance", "offline"]
    maintenance: MaintenanceWindow | None
    offline_until: datetime | None = None
    """When an outage ends, while a Scenario run has the station Offline."""
    can_transmit: bool


class InjectedOutage(BaseModel):
    """An outage to start now, with the id `ops` keeps it by."""

    id: int
    fault: StationOutage


class Contact(BaseModel):
    """The live link state: each station in contact, the Prime and uplink stations, and totals."""

    kind: Literal["contact"] = "contact"
    utc: datetime
    links: list[Link]
    """Catalogue order."""
    prime: str | None
    uplink_station: str | None
    command_frames_dropped: int
    """Command Frames dropped with no uplink station in contact, since the emulator started."""
    last_passes: list[LastPassTotals]
    last_frame: LastFrame | None
    stations: list[StationStatusAnswer]
    """Every station, in catalogue order."""


def _status_answer(
    station: GroundStation, utc: datetime, offline_until: datetime | None
) -> StationStatusAnswer:
    if offline_until is not None:
        return StationStatusAnswer(
            station_id=station.id,
            status="offline",
            maintenance=None,
            offline_until=offline_until,
            can_transmit=station.can_transmit,
        )
    status = station_status(station, utc)
    if isinstance(status, InMaintenance):
        return StationStatusAnswer(
            station_id=station.id,
            status="maintenance",
            maintenance=status.window,
            can_transmit=station.can_transmit,
        )
    return StationStatusAnswer(
        station_id=station.id,
        status="online",
        maintenance=None,
        can_transmit=station.can_transmit,
    )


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
    uplink_radio: UplinkRadio,
    simulator_link: FrameLink,
    commands_port: int | None,
    pass_log: PassLog,
    sband_radio: SbandRadio | None = None,
    yamcs_sband_link: FrameLink | None = None,
    sband_frames_port: int | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    position_every_s: float = POSITION_EVERY_S,
    refresh_time: Callable[[], None] | None = None,
    scenario: bool = False,
) -> FastAPI:
    """Build the emulator for `stations`, forwarding the Frames they hear to `yamcs_link`.

    It reads the true position from `read_position` every `position_every_s`, and listens for
    the Simulator's Frames on UDP `frames_port` and Yamcs's Command Frames on UDP
    `commands_port` (None: no listener, for tests that call it). The Command Frames the uplink
    station gets through go to `simulator_link`. `draws` decides which Frames are lost. Each
    finished Pass goes into `pass_log`, and so does each Pass in progress when the app stops.

    S-band's Frames arrive on UDP `sband_frames_port`, are decided by `sband_radio`'s budget, and
    go to `yamcs_sband_link`.

    `refresh_time`, when given, reads the clock behind `now` again before each position.

    The `scenario` form, a Scenario run's, adds the `/instructor/` reset that `ops` calls at each
    run's start.
    """
    emulator = GroundStationEmulator(
        stations,
        transmitter,
        yamcs_link.send,
        draws,
        uplink_radio=uplink_radio,
        send_up=simulator_link.send,
        log_pass=pass_log.append,
        sband=sband_radio,
        forward_sband=yamcs_sband_link.send if yamcs_sband_link else lambda _: None,
    )

    async def follow_the_spacecraft() -> None:
        while True:
            if refresh_time is not None:
                await asyncio.to_thread(refresh_time)
            reading = await asyncio.to_thread(read_position)
            if reading is None:
                emulator.update_position(now(), None)
            else:
                emulator.update_position(reading.utc, reading.teme, reading.imager_axis)
            await asyncio.sleep(position_every_s)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        yamcs_link.start()
        simulator_link.start()
        if yamcs_sband_link:
            yamcs_sband_link.start()
        transports = []
        loop = asyncio.get_running_loop()
        for port, receive in [
            (frames_port, emulator.receive),
            (commands_port, emulator.uplink),
            (sband_frames_port, emulator.receive_sband),
        ]:
            if port is not None:
                transport, _ = await loop.create_datagram_endpoint(
                    lambda receive=receive: _FrameReceiver(lambda frame: receive(frame, now())),
                    local_addr=("0.0.0.0", port),
                )
                transports.append(transport)
        follower = asyncio.create_task(follow_the_spacecraft())
        try:
            yield
        finally:
            follower.cancel()
            with suppress(asyncio.CancelledError):
                await follower
            for transport in transports:
                transport.close()
            emulator.cut_every_pass()
            simulator_link.stop()
            yamcs_link.stop()
            if yamcs_sband_link:
                yamcs_sband_link.stop()

    app = FastAPI(title="Thrax Ground Station Emulator", lifespan=lifespan)

    @app.get("/contact")
    def read_contact() -> Contact:
        """Return each live link, the Prime and uplink stations, the last Frame, every status."""
        current = now()
        prime = emulator.prime(current)
        uplink_station = emulator.uplink_station(current)
        last = emulator.last_forwarded
        return Contact(
            utc=current,
            links=[
                Link(
                    station_id=link.station.id,
                    station_name=link.station.name,
                    aos=link.aos,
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
                    uplink=UplinkAnswer(
                        eb_n0_db=link.uplink.budget.eb_n0_db,
                        link_margin_db=link.uplink.budget.link_margin_db,
                        command_frames_sent=link.uplink.command_frames_sent,
                    )
                    if link.uplink
                    else None,
                    sband=SbandAnswer(
                        eb_n0_db=link.sband.budget.eb_n0_db,
                        link_margin_db=link.sband.budget.link_margin_db,
                        frames_received=link.sband.frames_received,
                        frames_lost=link.sband.frames_lost,
                        no_sband=link.sband.no_sband,
                    )
                    if link.sband
                    else None,
                )
                for link in emulator.links(current)
            ],
            prime=prime.id if prime else None,
            uplink_station=uplink_station.id if uplink_station else None,
            command_frames_dropped=emulator.command_frames_dropped,
            last_passes=[
                LastPassTotals(
                    station_id=last_pass.station.id,
                    los=last_pass.los,
                    frames_received=last_pass.frames_received,
                    frames_lost=last_pass.frames_lost,
                    command_frames_sent=last_pass.command_frames_sent,
                )
                for last_pass in emulator.last_passes()
            ],
            last_frame=LastFrame(
                utc=last.utc, station_id=last.station.id, station_name=last.station.name
            )
            if last
            else None,
            stations=[
                _status_answer(
                    station, current, emulator.outages.offline_until(station.id, current)
                )
                for station in stations
            ],
        )

    @app.get("/passes")
    def read_passes(
        limit: Annotated[int, Query(ge=1, le=MOST_PASSES)] = 10,
    ) -> list[LoggedPass]:
        """Return the last passes from the pass log, the latest LOS first."""
        return pass_log.newest(limit)

    if scenario:

        @app.put("/instructor/faults", status_code=204)
        def schedule_outages(outages: list[ScheduledOutage]) -> None:
            """Replace the run's outages; each starts at its onset on the run's clock."""
            emulator.outages.schedule(outages)

        @app.post("/instructor/faults", status_code=201)
        def inject_outage(injected: InjectedOutage) -> ScheduledOutage:
            """Put a station Offline now, for the outage's hours."""
            if all(station.id != injected.fault.station for station in stations):
                raise HTTPException(422, f"There is no station {injected.fault.station}")
            outage = ScheduledOutage(id=injected.id, fault=injected.fault, onset=now())
            emulator.outages.add(outage)
            return outage

        @app.delete("/instructor/faults/{outage_id}")
        def clear_outage(outage_id: int) -> ScheduledOutage:
            """Bring the station back now."""
            try:
                return emulator.outages.clear(outage_id, now())
            except KeyError:
                raise HTTPException(404, f"The run has no outage {outage_id}") from None

        @app.get("/instructor/faults")
        def list_outages() -> list[ScheduledOutage]:
            """Return the run's outages, by onset."""
            return emulator.outages.listed()

        @app.post("/instructor/reset", status_code=204)
        def reset() -> None:
            """Forget the last run's links and Passes, and empty the pass log, for a new run."""
            emulator.reset()
            pass_log.clear()

    return app


spacecraft_model = load_spacecraft_model()
_scenario = os.environ.get("THRAX_SCENARIO") == "1"
# A Scenario run's emulator times everything on the run's clock, read from its Simulator.
_scenario_time = (
    ScenarioTime(os.environ.get("THRAX_SIM_CLOCK_URL", "http://scenario-sim:8001/clock"))
    if _scenario
    else None
)
app = create_app(
    stations=load_station_catalogue(),
    transmitter=spacecraft_model.radio.transmitter(),
    draws=random.Random(),  # seeded from the system
    read_position=SimulatorPosition(
        os.environ.get("THRAX_SIM_POSITION_URL", "http://sim:8001/position")
    ).read,
    yamcs_link=UdpFrameLink(
        os.environ.get("THRAX_YAMCS_HOST", "yamcs"),
        int(os.environ.get("THRAX_YAMCS_FRAMES_PORT", "10015")),
    ),
    frames_port=int(os.environ.get("THRAX_FRAMES_PORT", "10016")),
    uplink_radio=UplinkRadio(
        frequency_mhz=spacecraft_model.radio.uplink_frequency_mhz.value,
        data_rate_bps=spacecraft_model.radio.uplink_data_rate_bps.value,
        spacecraft_antenna_gain_dbi=spacecraft_model.receiver.antenna_gain_dbi.value,
        spacecraft_noise_temperature_k=spacecraft_model.receiver.system_noise_temperature_k.value,
    ),
    # The Simulator, which hands each Command Frame to the Onboard Software.
    simulator_link=UdpFrameLink(
        os.environ.get("THRAX_SIM_HOST", "sim"),
        int(os.environ.get("THRAX_SIM_COMMANDS_PORT", "10020")),
    ),
    commands_port=int(os.environ.get("THRAX_COMMANDS_PORT", "10018")),
    sband_radio=SbandRadio(
        frequency_mhz=spacecraft_model.sband.frequency_mhz.value,
        power_dbm=spacecraft_model.sband.transmit_power_dbm.value,
        data_rate_bps=spacecraft_model.sband.data_rate_bps.value,
        boresight_gain_dbi=spacecraft_model.sband.antenna_gain_dbi.value,
        beamwidth_deg=spacecraft_model.sband.beamwidth_deg.value,
        losses_db=spacecraft_model.sband.polarisation_loss_db.value
        + spacecraft_model.sband.atmospheric_loss_db.value
        + spacecraft_model.sband.pointing_and_cable_loss_db.value,
        required_eb_n0_db=spacecraft_model.sband.required_eb_n0_db.value,
        implementation_loss_db=spacecraft_model.sband.implementation_loss_db.value,
    ),
    # Yamcs's S-band link, which hands the File Downlink's PDUs to its CFDP service.
    yamcs_sband_link=UdpFrameLink(
        os.environ.get("THRAX_YAMCS_HOST", "yamcs"),
        int(os.environ.get("THRAX_YAMCS_SBAND_PORT", "10030")),
        wait_for_room_s=SBAND_WAIT_FOR_ROOM_S,
    ),
    sband_frames_port=int(os.environ.get("THRAX_SBAND_FRAMES_PORT", "10034")),
    pass_log=PassLog(Path(os.environ.get("THRAX_STATIONS_STATE", "/var/lib/thrax/stations-state"))),
    now=_scenario_time.now if _scenario_time else lambda: datetime.now(UTC),
    refresh_time=_scenario_time.refresh if _scenario_time else None,
    scenario=_scenario,
)
