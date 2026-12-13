"""The Scenario services that `ops` drives during a run: their clients, and the error they share."""

import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from urllib.parse import quote

import httpx2

from thrax.ops.fault_kinds import GROUND_KINDS

logger = logging.getLogger(__name__)

SCENARIO_YAMCS_INSTANCE = "thrax-scenario"

_ALARM_TABLES = ("alarms", "event_alarms")
"""Emptied again after the restart: as it stops, Yamcs writes the last counts of each alarm still
open, which then make a row with no trigger value that no reader can make sense of."""

# The tables a run fills: Telemetry, its values, Commands, alarms, events and Frames. The others
# (activities, the audit log) aren't the run's. There is no param_persistence: the Scenario
# instances' realtime processor doesn't persist values.
_RUN_TABLES = ("tm", "pp", "cmdhist", *_ALARM_TABLES, "events", "good_frames", "bad_frames")


SCENARIO_BUCKET = "payload-scenario"
"""Where a run's File Downlinks land: the thrax-scenario instance's CFDP bucket."""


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
        bucket: str = SCENARIO_BUCKET,
        timeout_s: float = 10.0,
    ) -> None:
        """Drive `instance` of the Yamcs at `base_url`, such as `http://yamcs:8090/yamcs`.

        Its File Downlinks land in `bucket`, which each run starts with empty.
        """
        self._base_url = base_url.rstrip("/")
        self._instance = instance
        self._bucket = bucket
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
        self._empty(_RUN_TABLES)
        self._post(f"archive/{self._instance}/parameterArchive:purge")
        self._empty_bucket()
        self._post(f"instances/{self._instance}:restart")
        self._wait_until_running()
        self._empty(_ALARM_TABLES)
        logger.info("Cleared Yamcs's %s for a new run", self._instance)

    def _empty(self, tables: tuple[str, ...]) -> None:
        for table in tables:
            self._post(
                f"archive/{self._instance}:executeSql", {"statement": f"delete from {table}"}
            )

    def _empty_bucket(self) -> None:
        """Delete every file the last run brought down."""
        objects = f"{self._base_url}/api/storage/buckets/{self._bucket}/objects"
        try:
            response = httpx2.get(objects, timeout=self._timeout_s)
            response.raise_for_status()
            for found in response.json().get("objects", []):
                httpx2.delete(
                    f"{objects}/{quote(found['name'], safe='')}", timeout=self._timeout_s
                ).raise_for_status()
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            raise ScenarioServiceError(
                f"Yamcs's {self._bucket} bucket couldn't be emptied ({error})"
            ) from error

    def _wait_until_running(self, wait_s: float = 30) -> None:
        deadline = time.monotonic() + wait_s
        while time.monotonic() < deadline:
            try:
                response = httpx2.get(
                    f"{self._base_url}/api/instances/{self._instance}", timeout=self._timeout_s
                )
                if response.is_success and response.json().get("state") == "RUNNING":
                    return
            except httpx2.HTTPError, ValueError:
                pass
            time.sleep(0.5)
        raise ScenarioServiceError(f"Yamcs's {self._instance} didn't come back after a restart")


@dataclass(frozen=True)
class SimulatorClock:
    """The run's Sim Clock as its Simulator reads it."""

    utc: datetime
    speed: int
    speed_in_force: int
    paused: bool
    held: bool


class ScenarioSimulator:
    """The Scenario Simulator's clock and its Instructor channel, which only `ops` calls."""

    def __init__(self, base_url: str, *, timeout_s: float = 5.0) -> None:
        """Drive the Scenario Simulator at `base_url`, such as `http://scenario-sim:8001`."""
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s

    def _send(self, method: str, path: str, body: object = None) -> None:
        try:
            response = httpx2.request(
                method, f"{self._base_url}{path}", json=body, timeout=self._timeout_s
            )
            response.raise_for_status()
        except httpx2.HTTPError as error:
            raise ScenarioServiceError(f"The Scenario Simulator didn't answer ({error})") from error

    def load(self, start: dict) -> None:
        """Replace whatever it flies with a fresh run from `start`."""
        self._send("POST", "/instructor/load", start)

    def set_clock(self, *, speed: int, paused: bool) -> None:
        """Pause, resume or change the run's speed."""
        self._send("PUT", "/instructor/clock", {"speed": speed, "paused": paused})

    def set_windows(self, windows: list[tuple[datetime, datetime]]) -> None:
        """Hold the run's clock at 1x from each AOS to its LOS."""
        self._send(
            "PUT",
            "/instructor/windows",
            [{"aos": aos.isoformat(), "los": los.isoformat()} for aos, los in windows],
        )

    def _answer(self, method: str, path: str, body: object = None) -> dict:
        try:
            response = httpx2.request(
                method, f"{self._base_url}{path}", json=body, timeout=self._timeout_s
            )
            response.raise_for_status()
            return response.json()
        except (httpx2.HTTPError, ValueError) as error:
            raise ScenarioServiceError(f"The Scenario Simulator didn't answer ({error})") from error

    def schedule_faults(self, faults: list[dict]) -> None:
        """Replace the run's Fault schedule: each an id, the Fault and its onset."""
        self._send("PUT", "/instructor/faults", faults)

    def inject_fault(self, fault_id: int, fault: dict) -> datetime:
        """Bring a Fault in now; return its onset on the run's clock."""
        answer = self._answer("POST", "/instructor/faults", {"id": fault_id, "fault": fault})
        return datetime.fromisoformat(answer["onset"])

    def clear_fault(self, fault_id: int) -> datetime:
        """End a Fault now; return when, on the run's clock."""
        answer = self._answer("DELETE", f"/instructor/faults/{fault_id}")
        return datetime.fromisoformat(answer["cleared_at"])

    def end(self) -> None:
        """Make it idle."""
        self._send("POST", "/instructor/end")

    def clock(self) -> SimulatorClock | None:
        """Return the run's clock, or None when the Simulator is idle."""
        try:
            response = httpx2.get(f"{self._base_url}/clock", timeout=self._timeout_s)
            response.raise_for_status()
            body = response.json()
            if body["mode"] == "idle":
                return None
            return SimulatorClock(
                utc=datetime.fromisoformat(body["utc"]),
                speed=body["speed"],
                speed_in_force=body["speed_in_force"],
                paused=body["paused"],
                held=body["held"],
            )
        except (httpx2.HTTPError, ValueError, KeyError) as error:
            raise ScenarioServiceError(f"The Scenario Simulator didn't answer ({error})") from error


class ScenarioGround:
    """The Scenario's Flight Dynamics and Ground Station Emulator, through their `/instructor/`."""

    def __init__(self, flight_dynamics_url: str, stations_url: str, *, timeout_s: float = 5.0):
        """Drive the services at their base URLs, such as `http://scenario-fd:8002`."""
        self._flight_dynamics_url = flight_dynamics_url.rstrip("/")
        self._stations_url = stations_url.rstrip("/")
        self._timeout_s = timeout_s

    def _post(self, url: str, body: object = None) -> None:
        try:
            httpx2.post(url, json=body, timeout=self._timeout_s).raise_for_status()
        except httpx2.HTTPError as error:
            raise ScenarioServiceError(f"{url} didn't answer ({error})") from error

    def _send(self, method: str, path: str, body: object = None) -> dict | None:
        try:
            response = httpx2.request(
                method, f"{self._stations_url}{path}", json=body, timeout=self._timeout_s
            )
            response.raise_for_status()
            return response.json() if response.content else None
        except (httpx2.HTTPError, ValueError) as error:
            raise ScenarioServiceError(
                f"The Scenario's Ground Station Emulator didn't answer ({error})"
            ) from error

    def schedule_outages(self, outages: list[dict]) -> None:
        """Replace the run's station outages: each an id, the Fault and its onset."""
        self._send("PUT", "/instructor/faults", outages)

    def inject_outage(self, fault_id: int, fault: dict) -> datetime:
        """Start a station outage now; return its onset on the run's clock."""
        answer = self._send("POST", "/instructor/faults", {"id": fault_id, "fault": fault})
        assert answer is not None
        return datetime.fromisoformat(answer["onset"])

    def clear_outage(self, fault_id: int) -> datetime:
        """End a station outage now; return when, on the run's clock."""
        answer = self._send("DELETE", f"/instructor/faults/{fault_id}")
        assert answer is not None
        return datetime.fromisoformat(answer["cleared_at"])

    def reset_stations(self) -> None:
        """Forget the last run's links and Passes."""
        self._post(f"{self._stations_url}/instructor/reset")

    def load_flight_dynamics(self, start: dict) -> None:
        """Predict from the run's element set, on the run's clock."""
        self._post(
            f"{self._flight_dynamics_url}/instructor/element-set",
            {
                "element_set": start["element_set"],
                "fetched_at": start["element_set_fetched_at"],
                "source": start["element_set_source"],
            },
        )

    def predicted_windows(self) -> list[tuple[datetime, datetime]] | None:
        """Return each predicted Pass's AOS and LOS, or None while none is predicted yet."""
        try:
            response = httpx2.get(f"{self._flight_dynamics_url}/passes", timeout=self._timeout_s)
            response.raise_for_status()
            body = response.json()
            if body.get("kind") != "passes":
                return None
            return [
                (datetime.fromisoformat(each["aos"]), datetime.fromisoformat(each["los"]))
                for each in body["passes"]
            ]
        except (httpx2.HTTPError, ValueError, KeyError, TypeError) as error:
            raise ScenarioServiceError(
                f"The Scenario's Flight Dynamics didn't answer ({error})"
            ) from error


class ScenarioServices(Protocol):
    """Every Scenario service a run needs, as `ops` drives them; each call raises on failure."""

    def clear_archive(self) -> None:
        """Empty the Scenario's Yamcs instance for a new run."""
        ...

    def load(self, start: dict) -> None:
        """Load the run's start into the Scenario services."""
        ...

    def set_yamcs_time(self, scenario_time: datetime, speed: int) -> None:
        """Run the Yamcs instance's clock from `scenario_time` at `speed`."""
        ...

    def set_clock(self, *, speed: int, paused: bool) -> None:
        """Set the run's clock in its Simulator."""
        ...

    def clock(self) -> SimulatorClock | None:
        """Return the run's clock, or None when the Simulator is idle."""
        ...

    def predicted_windows(self) -> list[tuple[datetime, datetime]] | None:
        """Return the run's predicted Passes' AOS and LOS, or None while none is predicted."""
        ...

    def set_windows(self, windows: list[tuple[datetime, datetime]]) -> None:
        """Hold the run's clock at 1x through `windows`."""
        ...

    def schedule_faults(self, faults: list[dict]) -> None:
        """Hand the Simulator the run's drawn Faults: each an id, the Fault and its onset."""
        ...

    def inject_fault(self, fault_id: int, fault: dict) -> datetime:
        """Bring a Fault in now; return its onset on the run's clock."""
        ...

    def clear_fault(self, fault_id: int, fault: dict) -> datetime:
        """End Fault `fault_id`, whose kind is in `fault`, now; return when, on the run's clock."""
        ...

    def end(self) -> None:
        """Make the Scenario services idle."""
        ...


class ScenarioServiceSet:
    """The real Scenario services: the Simulator, the ground and the Yamcs instance."""

    def __init__(
        self, *, simulator: ScenarioSimulator, ground: ScenarioGround, yamcs: ScenarioYamcs
    ) -> None:
        """Drive `simulator`, `ground` and `yamcs`."""
        self._simulator = simulator
        self._ground = ground
        self._yamcs = yamcs

    def clear_archive(self) -> None:
        """Empty the Scenario's Yamcs instance for a new run."""
        self._yamcs.clear()

    def load(self, start: dict) -> None:
        """Reset the stations, load the Simulator, then Flight Dynamics.

        Flight Dynamics predicts from the Simulator's clock, so it must find the run already there.
        """
        self._ground.reset_stations()
        self._simulator.load(start)
        self._ground.load_flight_dynamics(start)

    def set_yamcs_time(self, scenario_time: datetime, speed: int) -> None:
        """Run the Yamcs instance's clock from `scenario_time` at `speed`."""
        self._yamcs.set_time(scenario_time, speed)

    def set_clock(self, *, speed: int, paused: bool) -> None:
        """Set the run's clock in its Simulator."""
        self._simulator.set_clock(speed=speed, paused=paused)

    def clock(self) -> SimulatorClock | None:
        """Return the run's clock, or None when the Simulator is idle."""
        return self._simulator.clock()

    def predicted_windows(self) -> list[tuple[datetime, datetime]] | None:
        """Return the run's predicted Passes' AOS and LOS, or None while none is predicted."""
        return self._ground.predicted_windows()

    def set_windows(self, windows: list[tuple[datetime, datetime]]) -> None:
        """Hold the run's clock at 1x through `windows`."""
        self._simulator.set_windows(windows)

    def schedule_faults(self, faults: list[dict]) -> None:
        """Hand each service the run's drawn Faults it takes, by kind."""
        self._simulator.schedule_faults(
            [each for each in faults if each["fault"]["kind"] not in GROUND_KINDS]
        )
        self._ground.schedule_outages(
            [each for each in faults if each["fault"]["kind"] in GROUND_KINDS]
        )

    def inject_fault(self, fault_id: int, fault: dict) -> datetime:
        """Bring a Fault in now in the service that takes its kind; return its onset."""
        if fault["kind"] in GROUND_KINDS:
            return self._ground.inject_outage(fault_id, fault)
        return self._simulator.inject_fault(fault_id, fault)

    def clear_fault(self, fault_id: int, fault: dict) -> datetime:
        """End a Fault now in the service that holds it; return when, on the run's clock."""
        if fault["kind"] in GROUND_KINDS:
            return self._ground.clear_outage(fault_id)
        return self._simulator.clear_fault(fault_id)

    def end(self) -> None:
        """Make the Scenario Simulator idle."""
        self._simulator.end()
