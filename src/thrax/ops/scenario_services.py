"""The Scenario services that `ops` drives during a run: their clients, and the error they share."""

import logging
from datetime import datetime

import httpx2

logger = logging.getLogger(__name__)

SCENARIO_YAMCS_INSTANCE = "thrax-scenario"

# The tables a run fills: Telemetry, its values, Commands, alarms, events and Frames. The others
# (activities, the audit log) aren't the run's.
_RUN_TABLES = (
    "tm",
    "pp",
    "cmdhist",
    "alarms",
    "event_alarms",
    "events",
    "good_frames",
    "bad_frames",
    "param_persistence",
)


class ScenarioServiceError(Exception):
    """A Scenario service didn't answer, or refused; the run's start or change didn't happen."""


class ScenarioYamcs:
    """The Scenario's Yamcs instance: its simulation time, and clearing its archive between runs.

    The instance runs on Yamcs's simulation time service. Yamcs's SetTime replaces the time
    origin and the speed together (a speed sent alone sends the time back to the origin), so every
    change sends both: the Scenario time now, and the speed from now on.
    """

    def __init__(
        self,
        base_url: str,
        *,
        instance: str = SCENARIO_YAMCS_INSTANCE,
        timeout_s: float = 10.0,
    ) -> None:
        """Drive `instance` of the Yamcs at `base_url`, such as `http://yamcs:8090/yamcs`."""
        self._base_url = base_url.rstrip("/")
        self._instance = instance
        self._timeout_s = timeout_s

    def _post(self, path: str, body: dict | None = None) -> httpx2.Response:
        try:
            response = httpx2.post(
                f"{self._base_url}/api/{path}", json=body, timeout=self._timeout_s
            )
            response.raise_for_status()
        except httpx2.HTTPError as error:
            raise ScenarioServiceError(
                f"Yamcs's {self._instance} didn't answer ({error})"
            ) from error
        return response

    def set_time(self, scenario_time: datetime, speed: float) -> None:
        """Run the instance's clock from `scenario_time` at `speed` (0 holds it there)."""
        self._post(
            f"instances/{self._instance}:setTime",
            {
                "time0": scenario_time.isoformat().replace("+00:00", "Z"),
                "elapsedTime": 0,
                "speed": speed,
            },
        )

    def mission_time(self) -> datetime:
        """Return the instance's current time."""
        try:
            response = httpx2.get(
                f"{self._base_url}/api/instances/{self._instance}", timeout=self._timeout_s
            )
            response.raise_for_status()
            return datetime.fromisoformat(response.json()["missionTime"])
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            raise ScenarioServiceError(
                f"Yamcs's {self._instance} didn't answer ({error})"
            ) from error

    def clear(self) -> None:
        """Empty the instance's archive and restart it, so a run starts with nothing of the last.

        The restart drops the realtime values and active alarms Yamcs keeps in memory, and resets
        the time to real UTC: set the time again afterwards.
        """
        for table in _RUN_TABLES:
            self._post(
                f"archive/{self._instance}:executeSql", {"statement": f"delete from {table}"}
            )
        self._post(f"archive/{self._instance}/parameterArchive:purge")
        self._post(f"instances/{self._instance}:restart")
        logger.info("Cleared Yamcs's %s for a new run", self._instance)
