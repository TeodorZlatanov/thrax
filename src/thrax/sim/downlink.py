"""BALKAN-2-SIM's transmitter: a Frame a second of what the Onboard Software has waiting."""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from thrax.sim.ccsds import FRAME_DATA_FIELD_LENGTH, SMALLEST_IDLE_PACKET, tm_frame
from thrax.sim.onboard.software import OnboardSoftware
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
    """Each second, brings the spacecraft to now, ticks the Onboard Software, and sends a Frame.

    The Frame carries what the Onboard Software has waiting, Housekeeping first, as much as fits;
    every packet takes the next sequence count. A second with nothing to send, or with the
    transmitter off, sends no Frame. Whether a ground station hears a Frame is the Ground Station
    Emulator's business, not the spacecraft's.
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

    def transmit(self, now: datetime) -> bytes | None:
        """Bring everything to `now`, send one Frame and return it; None when nothing went."""
        self._spacecraft.advance_to(now)
        self._apply_switches()
        self._onboard_software.tick(now, self._spacecraft.power_readings())
        self._apply_switches()
        if not self._onboard_software.transmitter_on:
            return None
        packets = self._onboard_software.take_packets(
            FRAME_DATA_FIELD_LENGTH - SMALLEST_IDLE_PACKET
        )
        if not packets:
            return None
        sent_before = self._spacecraft.state
        # Each counter counts the Frame or packet it is carried in.
        frame_count = sent_before.frames_sent + 1
        frame = tm_frame(
            [
                outgoing.packet(sent_before.packets_sent + 1 + index)
                for index, outgoing in enumerate(packets)
            ],
            master_count=frame_count,
            virtual_count=frame_count,
        )
        self._spacecraft.count_downlink(packets=len(packets))
        self._send(frame)
        return frame

    def _apply_switches(self) -> None:
        self._spacecraft.switch(loads_of(self._onboard_software))


def loads_of(onboard_software: OnboardSoftware) -> Loads:
    """Return the loads the Onboard Software has switched, for the physics to follow."""
    return Loads(
        platform_safe=onboard_software.platform_draw_safe,
        transmitter_on=onboard_software.transmitter_on,
    )
