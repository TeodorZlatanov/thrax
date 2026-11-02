"""The playhead of an open stretch: one Yamcs replay processor on Replay's instance.

The processor plays the instance's archive by each packet's onboard time, at a chosen speed. It
is persistent, since nothing in Yamcs subscribes to it, and Yamcs ends one that isn't at once.
"""

import json
from datetime import datetime
from typing import Literal, Protocol

import httpx2
from pydantic import BaseModel

PROCESSOR = "replay"
PROCESSOR_TYPE = "replay-archive"
"""processor.yaml's type for it: a replay that decodes every parameter, as the realtime one does."""

Speed = Literal[1, 10, 60]


class Playhead(BaseModel):
    """Where a Replay is: its time, whether it plays, and how fast; `none` while nothing is open."""

    state: Literal["none", "paused", "playing", "ended"]
    at: datetime | None = None
    speed: int = 1


class PlayheadUnavailable(Exception):
    """Yamcs couldn't be reached, or refused; the message says why."""


class ReplayProcessor(Protocol):
    """The replay processor as the replay service drives it."""

    def create(self, start: datetime, stop: datetime) -> None:
        """Make the processor over `start` to `stop`, paused at `start`, replacing any other."""
        ...

    def delete(self) -> None:
        """Delete the processor, if there is one."""
        ...

    def playhead(self) -> Playhead:
        """Return where the processor is."""
        ...

    def play(self) -> None:
        """Play on from the playhead, or from the start once it has ended."""
        ...

    def pause(self) -> None:
        """Hold the playhead where it is."""
        ...

    def seek(self, at: datetime, *, playing: bool) -> None:
        """Move the playhead to `at`, then play on or hold there."""
        ...

    def set_speed(self, speed: Speed) -> None:
        """Play at `speed` times real time from now on."""
        ...


_STATES: dict[str, Literal["paused", "playing", "ended"]] = {
    "INITIALIZATION": "paused",
    "PAUSED": "paused",
    "RUNNING": "playing",
}


class YamcsReplayProcessor:
    """The `replay` processor on `instance` of the Yamcs at `base_url`, through its HTTP API."""

    def __init__(
        self,
        base_url: str,
        instance: str,
        *,
        timeout_s: float = 10.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Drive the processor through Yamcs's API; tests hand in a `transport` that answers."""
        self._url = f"{base_url.rstrip('/')}/api/processors/{instance}/{PROCESSOR}"
        self._processors_url = f"{base_url.rstrip('/')}/api/processors"
        self._instance = instance
        self._client = httpx2.Client(transport=transport, timeout=timeout_s)

    def create(self, start: datetime, stop: datetime) -> None:
        """Make the processor over `start` to `stop`, at real time, paused at `start`."""
        self.delete()
        config = {
            "start": _iso(start),
            "stop": _iso(stop),
            "speed": {"type": "REALTIME", "param": 1},
            "endAction": "STOP",
            "autostart": False,
        }
        self._send(
            "POST",
            self._processors_url,
            {
                "instance": self._instance,
                "name": PROCESSOR,
                "type": PROCESSOR_TYPE,
                "persistent": True,
                # Yamcs takes a processor's config as a JSON string inside the request.
                "config": json.dumps(config),
            },
        )

    def delete(self) -> None:
        """Delete the processor; one already gone is fine."""
        self._send("DELETE", self._url, missing_ok=True)

    def playhead(self) -> Playhead:
        """Return the processor's time, state and speed; `none` when there is no processor."""
        body = self._send("GET", self._url, missing_ok=True)
        if body is None:
            return Playhead(state="none")
        request = body.get("replayRequest", {})
        replay_state = str(body.get("replayState"))
        # Before it first plays, Yamcs gives the processor the time 1970: it is at its start.
        at = request.get("start") if replay_state == "INITIALIZATION" else body.get("time")
        return Playhead(
            state=_STATES.get(replay_state, "ended"),
            at=at,
            speed=round(float(request.get("speed", {}).get("param", 1))),
        )

    def play(self) -> None:
        """Play on; once the processor has ended, play again from its start."""
        body = self._send("GET", self._url, missing_ok=True)
        if body is None:
            raise PlayheadUnavailable("No stretch is open in Yamcs")
        if _STATES.get(str(body.get("replayState")), "ended") == "ended":
            self._send("PATCH", self._url, {"seek": body["replayRequest"]["start"]})
        else:
            self._send("PATCH", self._url, {"state": "running"})

    def pause(self) -> None:
        """Hold the playhead."""
        self._send("PATCH", self._url, {"state": "paused"})

    def seek(self, at: datetime, *, playing: bool) -> None:
        """Move the playhead; Yamcs plays on after a seek, so holding needs a pause after it."""
        self._send("PATCH", self._url, {"seek": _iso(at)})
        if not playing:
            self.pause()

    def set_speed(self, speed: Speed) -> None:
        """Play at `speed` times real time."""
        self._send("PATCH", self._url, {"speed": f"{speed}x"})

    def _send(
        self, method: str, url: str, body: dict | None = None, *, missing_ok: bool = False
    ) -> dict | None:
        try:
            response = self._client.request(method, url, json=body)
        except httpx2.HTTPError as error:
            raise PlayheadUnavailable(f"Yamcs can't be reached ({error})") from error
        if response.status_code == 404 and missing_ok:
            return None
        if response.status_code >= 400:
            raise PlayheadUnavailable(f"Yamcs refused ({response.status_code}: {response.text})")
        return response.json() if response.content else {}


def _iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")
