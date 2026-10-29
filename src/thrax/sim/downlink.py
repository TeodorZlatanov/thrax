"""BALKAN-2-SIM's transmitter: one Housekeeping Frame a second, always on in milestone 2."""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from thrax.sim.ccsds import tm_frame
from thrax.sim.housekeeping import Housekeeping, OnboardMode, TransmitterState, housekeeping_packet
from thrax.sim.spacecraft import Spacecraft


class FrameLink(Protocol):
    """Where the transmitter's Frames go: the Ground Station Emulator, or a fake in tests."""

    def start(self) -> None:
        """Get ready to send."""

    def stop(self) -> None:
        """Stop sending and let go of resources."""

    def send(self, frame: bytes) -> bool:
        """Send one Frame; return whether it left."""
        ...


class Downlink:
    """Builds each second's Housekeeping Frame from the spacecraft and hands it to `send`.

    Whether a ground station hears it is the Ground Station Emulator's business, not the
    spacecraft's: the transmitter sends every second, in view of a station or not.
    """

    def __init__(
        self,
        spacecraft: Spacecraft,
        send: Callable[[bytes], object],
        *,
        live_mission_start: datetime,
        transmit_power_dbm: float,
    ) -> None:
        """Downlink `spacecraft`'s Housekeeping through `send`."""
        self._spacecraft = spacecraft
        self._send = send
        self._live_mission_start = live_mission_start
        self._transmit_power_dbm = transmit_power_dbm

    def transmit(self, now: datetime) -> bytes:
        """Advance the spacecraft to `now`, send one Housekeeping Frame, and return it."""
        self._spacecraft.advance_to(now)
        self._spacecraft.count_downlink()
        state = self._spacecraft.state
        power = self._spacecraft.power_readings()
        sample = Housekeeping(
            state_of_charge_pct=power.state_of_charge_pct,
            battery_voltage_v=power.battery_voltage_v,
            battery_current_a=power.battery_current_a,
            solar_input_w=power.solar_input_w,
            solar_array_current_a=power.solar_array_current_a,
            bus_load_w=power.bus_load_w,
            mode=OnboardMode.NOMINAL,
            uptime_s=int((now - self._live_mission_start).total_seconds()),
            transmitter=TransmitterState.ON,
            transmit_power_dbm=self._transmit_power_dbm,
            packets_sent=state.packets_sent,
        )
        packet = housekeeping_packet(sample, sequence_count=state.packets_sent, utc=now)
        frame = tm_frame(packet, master_count=state.frames_sent, virtual_count=state.frames_sent)
        self._send(frame)
        return frame
