"""An ESA week's values into the thrax-replay-esa instance, set at their own timestamps.

ESA-ADB holds values, not Frames, so each channel is a local parameter that Yamcs's realtime
processor takes through its API and records, generation time and all. A replay processor then
plays them back as it plays CatSat's decoded packets.
"""

from collections.abc import Callable, Sequence
from datetime import datetime
from typing import NamedTuple

import httpx2

from thrax.replay.opening import ReplayArchiveUnavailable, clear_instance

VALUES_PER_REQUEST = 400
"""Yamcs refuses a request body much over 64 KB: 400 values are about 50 KB.

Measured on 2026-11-02 against Yamcs 5.13.7, 400 a request goes at about 54,000 values a second."""

_WEEK_TABLES = ("pp", "events")


class ChannelValue(NamedTuple):
    """One sample of one Mission 2 channel: its number (1 to 100), its time, and its value."""

    channel: int
    at: datetime
    value: float


def parameter_name(channel: int) -> str:
    """The channel's parameter in the ESA spacecraft database."""
    return f"/ESA/CHANNEL_{channel}"


class YamcsEsaValues:
    """The thrax-replay-esa instance of the Yamcs at `base_url`, filled with a week's values."""

    def __init__(
        self,
        base_url: str,
        instance: str,
        *,
        timeout_s: float = 30.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        """Clear and fill `instance` through Yamcs's API; tests hand in a `transport`."""
        self._base_url = base_url.rstrip("/")
        self._instance = instance
        self._timeout_s = timeout_s
        self._client = httpx2.Client(transport=transport, timeout=timeout_s)

    def clear(self) -> None:
        """Delete the last week's values, then restart the instance afresh."""
        clear_instance(self._base_url, self._instance, _WEEK_TABLES, self._timeout_s, self._client)

    def push(self, values: Sequence[ChannelValue], report: Callable[[int], None]) -> None:
        """Set every value at its own time, oldest first, 400 to a request, reporting progress.

        Yamcs's realtime path expects time order: pushed channel by channel, 89 of 5,000 values
        sharing their times with another channel's were silently lost (measured 2026-11-02); in
        time order none were. Raises ReplayArchiveUnavailable when Yamcs refuses or can't be
        reached.
        """
        url = f"{self._base_url}/api/processors/{self._instance}/realtime/parameters:batchSet"
        sent = 0
        batch: list[dict] = []
        for value in sorted(values, key=lambda each: (each.at, each.channel)):
            batch.append(
                {
                    "id": {"name": parameter_name(value.channel)},
                    "value": {"type": "DOUBLE", "doubleValue": value.value},
                    "generationTime": value.at.isoformat().replace("+00:00", "Z"),
                }
            )
            if len(batch) == VALUES_PER_REQUEST:
                sent += self._send(url, batch)
                report(sent)
                batch = []
        if batch:
            sent += self._send(url, batch)
            report(sent)

    def _send(self, url: str, batch: list[dict]) -> int:
        try:
            response = self._client.post(url, json={"request": batch})
        except httpx2.HTTPError as error:
            raise ReplayArchiveUnavailable(f"Yamcs can't be reached ({error})") from error
        if response.status_code >= 400:
            raise ReplayArchiveUnavailable(
                f"Yamcs refused the values ({response.status_code}: {response.text[:200]})"
            )
        return len(batch)
