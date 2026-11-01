"""BALKAN-2-SIM's transmitter: a Frame a second of what the Onboard Software has waiting."""

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol

from thrax.sim.attitude import Actuators
from thrax.sim.ccsds import (
    DUMP_CHANNEL,
    FRAME_DATA_FIELD_LENGTH,
    LIVE_CHANNEL,
    SMALLEST_IDLE_PACKET,
    tm_frame,
)
from thrax.sim.onboard.software import OnboardSoftware, Outgoing
from thrax.sim.onboard.store import DUMPED_PER_SECOND
from thrax.sim.power import Loads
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
    """Each second, brings the spacecraft to now, ticks the Onboard Software, and sends Frames.

    The live channel's Frame carries what the Onboard Software has waiting, Housekeeping first, as
    much as fits. During a Dump a second Frame, on the dump channel, carries the next dumped
    packets. Every packet takes the next sequence count. A second with nothing to send, or with the
    transmitter off, sends no Frame, so a Dump waits for the transmitter. Whether a ground station
    hears a Frame is the Ground Station Emulator's business, not the spacecraft's.
    """

    def __init__(
        self,
        spacecraft: Spacecraft,
        onboard_software: OnboardSoftware,
        send: Callable[[bytes], object],
    ) -> None:
        """Downlink what `onboard_software` has waiting on `spacecraft` through `send`."""
        self._spacecraft = spacecraft
        self._onboard_software = onboard_software
        self._send = send

    def transmit(self, now: datetime) -> list[bytes]:
        """Bring everything to `now`, send this second's Frames and return them, live first."""
        self._spacecraft.advance_to(now)
        self._apply_switches()
        self._onboard_software.tick(now, self._spacecraft.readings())
        self._apply_switches()
        if not self._onboard_software.transmitter_on:
            return []
        room = FRAME_DATA_FIELD_LENGTH - SMALLEST_IDLE_PACKET
        live = self._onboard_software.take_packets(room)
        dumped = self._onboard_software.take_dumped(room, most=DUMPED_PER_SECOND)
        frames = [self._send_frame(live, channel=LIVE_CHANNEL)] if live else []
        if dumped:
            frames.append(self._send_frame(dumped, channel=DUMP_CHANNEL))
        return frames

    def _send_frame(self, packets: Sequence[Outgoing], *, channel: int) -> bytes:
        sent_before = self._spacecraft.state
        # Each counter counts the Frame or packet it is carried in.
        dump_count = sent_before.dump_frames_sent
        virtual_count = (
            dump_count if channel == DUMP_CHANNEL else sent_before.frames_sent - dump_count
        )
        frame = tm_frame(
            [
                outgoing.packet(sent_before.packets_sent + 1 + index)
                for index, outgoing in enumerate(packets)
            ],
            master_count=sent_before.frames_sent + 1,
            virtual_count=virtual_count + 1,
            virtual_channel=channel,
        )
        self._spacecraft.count_downlink(len(packets), dumped=channel == DUMP_CHANNEL)
        self._send(frame)
        return frame

    def _apply_switches(self) -> None:
        self._spacecraft.switch(loads_of(self._onboard_software))
        self._spacecraft.actuate(actuators_of(self._onboard_software))


def loads_of(onboard_software: OnboardSoftware) -> Loads:
    """Return the loads the Onboard Software has switched, for the physics to follow."""
    return Loads(
        platform_safe=onboard_software.platform_draw_safe,
        transmitter_on=onboard_software.transmitter_on,
        heater_on=onboard_software.heater_on,
        imager_capturing=onboard_software.imager_capturing,
        sband_on=onboard_software.sband_on,
    )


def actuators_of(onboard_software: OnboardSoftware) -> Actuators:
    """Return the actuator commands the ADCS last gave, for the physics to hold."""
    command = onboard_software.adcs_command
    return Actuators(wheel_torque_nm=command.wheel_torque_nm, dipole_am2=command.dipole_am2)
