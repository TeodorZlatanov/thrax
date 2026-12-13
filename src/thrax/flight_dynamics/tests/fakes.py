import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from thrax.flight_dynamics.celestrak import CelesTrakUnavailable
from thrax.flight_dynamics.sim_clock import ClockTime

ELEMENT_SET_FILE = Path(__file__).parents[2] / "astro/tests/data/balkan-2-2026-10-27T23-00-01.json"
RECORDED_ELEMENT_SET = json.loads(ELEMENT_SET_FILE.read_text())["omm"]
RECORDED_EPOCH = datetime(2026, 10, 27, 23, 0, 1, 327680, tzinfo=UTC)


def element_set_with_epoch(epoch: datetime) -> dict:
    """The recorded element set, relabelled with another epoch."""
    relabelled = copy.deepcopy(RECORDED_ELEMENT_SET)
    relabelled["EPOCH"] = epoch.replace(tzinfo=None).isoformat(timespec="microseconds")
    return relabelled


class FakeCelesTrak:
    """Answers with the queued element sets, or fails while `failing` is set; counts requests."""

    url = "https://celestrak.test/NORAD/elements/gp.php?CATNR=69024&FORMAT=JSON"

    def __init__(self, *element_sets: dict) -> None:
        self.queue = list(element_sets)
        self.failing = False
        self.requests = 0

    def fetch(self) -> dict:
        self.requests += 1
        if self.failing:
            raise CelesTrakUnavailable("HTTP 503 Service Unavailable")
        return self.queue.pop(0) if len(self.queue) > 1 else self.queue[0]


class FakeSimClock:
    """A Sim Clock that stands still until a test moves it."""

    def __init__(self, utc: datetime, *, answering: bool = True) -> None:
        self.utc = utc
        self.answering = answering
        self.retries = 0

    def advance(self, by: timedelta) -> None:
        self.utc += by

    def read(self) -> ClockTime:
        return ClockTime(utc=self.utc, source="sim" if self.answering else "fallback")

    def retry_now(self) -> None:
        self.retries += 1


def no_passes(orbit, stations, **window) -> list[list]:
    """A pass finder that finds nothing at once, for tests that aren't about passes."""
    return [[] for _ in stations]


def no_eclipses(orbit, **window) -> list:
    """An eclipse finder that finds nothing at once, for tests that aren't about eclipses."""
    return []
