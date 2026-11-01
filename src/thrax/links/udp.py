"""Sending Frames as UDP datagrams, one Frame each, as Yamcs's frame link expects them."""

import logging
import socket
import threading

RESOLVE_EVERY_S = 10.0
SBAND_WAIT_FOR_ROOM_S = 0.05
"""How long an S-band send may wait for the buffer to drain: a Frame takes microseconds locally."""

logger = logging.getLogger(__name__)


class UdpFrameLink:
    """Sends each Frame to `host:port` without ever blocking the sender.

    A background thread looks the host up every `RESOLVE_EVERY_S`. Docker takes seconds to say a
    stopped service's name doesn't exist, which would stall a once-a-second sender, and a
    restarted service can come back on a new address. Like a radio link, nothing is retried:
    a Frame sent while the address is unknown is lost.
    """

    def __init__(
        self,
        host: str,
        port: int,
        *,
        resolve_every_s: float = RESOLVE_EVERY_S,
        wait_for_room_s: float = 0.0,
    ) -> None:
        """Send to `host:port`, once `start` has been called.

        With `wait_for_room_s`, a send waits that long at most for room in the socket's buffer.
        S-band sends a second's 224 Frames, 250 kB, at once, more than the kernel's 212 kB buffer
        holds, so its Frames would otherwise be lost before they leave.
        """
        self._host = host
        self._port = port
        self._resolve_every_s = resolve_every_s
        self._address: tuple[str, int] | None = None
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if wait_for_room_s > 0:
            self._socket.settimeout(wait_for_room_s)
        else:
            self._socket.setblocking(False)
        self._stopping = threading.Event()
        self._resolver = threading.Thread(target=self._resolve_until_stopped, daemon=True)
        self._failing = False

    def start(self) -> None:
        """Start looking the host up."""
        self._resolver.start()

    def stop(self) -> None:
        """Stop looking the host up, and close the socket."""
        self._stopping.set()
        self._socket.close()

    def send(self, frame: bytes) -> bool:
        """Send one Frame; return whether it left, logging only when sending starts failing."""
        address = self._address
        try:
            if address is None:
                raise OSError(f"{self._host} not resolved yet")
            self._socket.sendto(frame, address)
        except OSError as error:
            if not self._failing:
                logger.warning("Frames to %s:%s are being lost: %s", self._host, self._port, error)
            self._failing = True
            return False
        if self._failing:
            logger.info("Frames to %s:%s are going through again", self._host, self._port)
        self._failing = False
        return True

    def _resolve_until_stopped(self) -> None:
        while not self._stopping.is_set():
            try:
                found = socket.getaddrinfo(
                    self._host, self._port, socket.AF_INET, socket.SOCK_DGRAM
                )
                host, port = found[0][4][:2]
                self._address = (str(host), int(port))
            except OSError:
                self._address = None
            self._stopping.wait(self._resolve_every_s)
