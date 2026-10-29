"""BALKAN-2-SIM's transmitter: one Frame a second, Housekeeping first, then waiting reports."""

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol

from thrax.sim.ccsds import FRAME_DATA_FIELD_LENGTH, SMALLEST_IDLE_PACKET, tm_frame
from thrax.sim.housekeeping import Housekeeping, OnboardMode, TransmitterState, housekeeping_packet
from thrax.sim.onboard.software import Report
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
    """Builds each second's Frame from the spacecraft and hands it to `send`.

    The Frame carries Housekeeping, then as many of the Onboard Software's waiting reports as fit;
    the rest wait for the next second. Every packet takes the next sequence count. Whether a
    ground station hears the Frame is the Ground Station Emulator's business, not the
    spacecraft's: the transmitter sends every second, in view of a station or not.
    """

    def __init__(
        self,
        spacecraft: Spacecraft,
        send: Callable[[bytes], object],
        *,
        live_mission_start: datetime,
        transmit_power_dbm: float,
        take_reports: Callable[[int], Sequence[Report]],
    ) -> None:
        """Send `spacecraft`'s Housekeeping and the reports `take_reports` gives up through `send`.

        `take_reports` is given the octets left in the Frame.
        """
        self._spacecraft = spacecraft
        self._send = send
        self._live_mission_start = live_mission_start
        self._transmit_power_dbm = transmit_power_dbm
        self._take_reports = take_reports

    def transmit(self, now: datetime) -> bytes:
        """Advance the spacecraft to `now`, send one Frame, and return it."""
        self._spacecraft.advance_to(now)
        sent_before = self._spacecraft.state
        # Each counter counts the Frame or packet it is carried in.
        frame_count = sent_before.frames_sent + 1
        housekeeping_count = sent_before.packets_sent + 1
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
            packets_sent=housekeeping_count,
        )
        housekeeping = housekeeping_packet(sample, sequence_count=housekeeping_count, utc=now)
        room = FRAME_DATA_FIELD_LENGTH - SMALLEST_IDLE_PACKET - len(housekeeping)
        reports = [
            report.packet(housekeeping_count + 1 + index)
            for index, report in enumerate(self._take_reports(room))
        ]
        frame = tm_frame(
            [housekeeping, *reports], master_count=frame_count, virtual_count=frame_count
        )
        self._spacecraft.count_downlink(packets=1 + len(reports))
        self._send(frame)
        return frame
