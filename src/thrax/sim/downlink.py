"""BALKAN-2-SIM's transmitter: a Frame a second of what the Onboard Software has waiting."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol

from thrax.sim.attitude import Actuators
from thrax.sim.ccsds import (
    CFDP_APID,
    DUMP_CHANNEL,
    FRAME_DATA_FIELD_LENGTH,
    LIVE_CHANNEL,
    SBAND_CHANNEL,
    SBAND_FRAME_LENGTH,
    SMALLEST_IDLE_PACKET,
    SPACECRAFT_ID,
    space_packet,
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


SBAND_FRAMES_PER_SECOND = 224
"""2 Mbit/s in 1115-octet Frames, one CFDP PDU each."""
SBAND_SLICES = 8
"""A second's S-band Frames go in this many slices across it: in one burst of 250 kB, Yamcs's
receive buffer overflows now and then."""


async def send_paced(frames: Sequence[bytes], send: Callable[[bytes], object]) -> None:
    """Send `frames` spread across the next second, in `SBAND_SLICES` slices."""
    size = -(-len(frames) // SBAND_SLICES)
    for start in range(0, len(frames), size):
        for frame in frames[start : start + size]:
            send(frame)
        await asyncio.sleep(1 / SBAND_SLICES)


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
        *,
        spacecraft_id: int = SPACECRAFT_ID,
    ) -> None:
        """Downlink what `onboard_software` has waiting on `spacecraft` through `send`.

        Every Frame carries `spacecraft_id`. S-band's Frames, the File Downlink's, wait in
        `sband_frames` for the caller to send across the second.
        """
        self._spacecraft = spacecraft
        self._onboard_software = onboard_software
        self._send = send
        self._spacecraft_id = spacecraft_id
        self._sband_count = 0
        self.sband_frames: list[bytes] = []
        """This second's S-band Frames, made by the last `transmit`."""

    def transmit(self, now: datetime, *, sband_heard: bool = True) -> list[bytes]:
        """Bring everything to `now`, send this second's UHF Frames and return them.

        The second's S-band Frames are left in `sband_frames`. With `sband_heard` false, as when
        a run's clock runs fast between Passes, the S-band PDUs go as if sent and lost, without
        building Frames nobody could hear.
        """
        self._spacecraft.advance_to(now)
        self._apply_switches()
        self._onboard_software.tick(now, self._spacecraft.readings())
        self._apply_switches()
        pdus = self._onboard_software.take_sband_pdus(SBAND_FRAMES_PER_SECOND, now)
        self.sband_frames = (
            self._sband_second(pdus) if sband_heard and self._onboard_software.sband_on else []
        )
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
            spacecraft_id=self._spacecraft_id,
        )
        self._spacecraft.count_downlink(len(packets), dumped=channel == DUMP_CHANNEL)
        self._send(frame)
        return frame

    def _sband_second(self, pdus: Sequence[bytes]) -> list[bytes]:
        """The second's S-band Frames: the PDUs, then idle Frames up to the S-band rate.

        A transmitter that is on keeps its link full, as a real one does, so a station hears
        S-band whenever it can, whether or not a File Downlink has anything left to send.
        """
        frames = [self._sband_frame(pdu) for pdu in pdus]
        idle = [self._sband_frame(None) for _ in range(SBAND_FRAMES_PER_SECOND - len(frames))]
        return frames + idle

    def _sband_frame(self, pdu: bytes | None) -> bytes:
        """A Frame carrying `pdu`, or with None only the idle packet, which Yamcs discards."""
        self._sband_count += 1
        count = self._sband_count
        packets = (
            [] if pdu is None else [space_packet(CFDP_APID, count, pdu, secondary_header=False)]
        )
        return tm_frame(
            packets,
            master_count=count,
            virtual_count=count,
            virtual_channel=SBAND_CHANNEL,
            frame_length=SBAND_FRAME_LENGTH,
            spacecraft_id=self._spacecraft_id,
        )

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
