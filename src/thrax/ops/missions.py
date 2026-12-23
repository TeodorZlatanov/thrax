"""The missions a request can name, and the records, Yamcs instance and clock of each."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from fastapi import HTTPException, Query
from psycopg_pool import ConnectionPool

from thrax.fleet.registry import FleetSpacecraft
from thrax.ops.anomalies import Anomalies
from thrax.ops.fleet_client import KnownFleet
from thrax.ops.flight_dynamics_client import FlightDynamicsSource
from thrax.ops.logbook import LIVE, Logbook
from thrax.ops.runs import Runs
from thrax.ops.scenario_runner import ScenarioRunner, ServicesDown
from thrax.ops.scenario_runs import ScenarioRuns
from thrax.ops.stations_client import StationsSource
from thrax.ops.yamcs_changes import YamcsChanges
from thrax.ops.yamcs_client import YamcsSource
from thrax.spacecraft_model.figures import ModelName

type Mission = Annotated[str, Query(pattern=r"^(live(-[0-9]+)?|[0-9]+)$")]
"""Whose records a request reads or writes: `live` for BALKAN-2-SIM's Live Mission, `live-` and the
catalogue number for another spacecraft's, or a Scenario run's id."""

type MissionOrFleet = Annotated[str, Query(pattern=r"^(fleet|live(-[0-9]+)?|[0-9]+)$")]
"""Whose records a request reads: one mission's, or with `fleet` every spacecraft's together."""

FLEET = "fleet"


@dataclass(frozen=True)
class SpacecraftServices:
    """One added spacecraft's services, as the ops service reads them."""

    stations: StationsSource
    flight_dynamics: FlightDynamicsSource
    yamcs: YamcsSource


@dataclass(frozen=True)
class MissionRecords:
    """One mission's records, the Yamcs instance its checks read, and its clock."""

    logbook: Logbook
    runs: Runs
    anomalies: Anomalies
    yamcs: YamcsSource
    yamcs_changes: YamcsChanges
    now: Callable[[], datetime]
    flight_dynamics: FlightDynamicsSource | None = None
    """None for a run with no Scenario Flight Dynamics, as in tests."""
    model: ModelName = "6U"
    has_imager: bool = True
    """The spacecraft model the mission flies."""


class Missions:
    """Finds the records of the mission a request names, and refuses one it can't have.

    A refusal is raised as the HTTP answer to the request.
    """

    def __init__(
        self,
        pool: ConnectionPool,
        *,
        live: MissionRecords,
        fleet: KnownFleet,
        services_of: Callable[[FleetSpacecraft], SpacecraftServices] | None,
        runner: ScenarioRunner,
        scenario_runs: ScenarioRuns,
        scenario_yamcs: YamcsSource,
        scenario_flight_dynamics: FlightDynamicsSource | None,
    ) -> None:
        """Answer `live` for BALKAN-2-SIM, and look every other mission up when it is asked for.

        An added spacecraft is one of `fleet`, read through `services_of` (none: there are no
        others). A Scenario run is one of `scenario_runs`, on the clock of `runner`.
        """
        self._pool = pool
        self._live = live
        self._fleet = fleet
        self._services_of = services_of
        self._runner = runner
        self._scenario_runs = scenario_runs
        self._scenario_yamcs = scenario_yamcs
        self._scenario_flight_dynamics = scenario_flight_dynamics

    def of(self, mission: str, *, writing: bool = False) -> MissionRecords:
        """Return `mission`'s records; writing to a run that has ended is refused with 409."""
        if mission == LIVE:
            return self._live
        if mission.startswith(LIVE):
            return self._of_spacecraft(mission, writing=writing)
        active = self._scenario_runs.active()
        if writing and (active is None or str(active.id) != mission):
            raise HTTPException(409, "The run has ended.")
        return MissionRecords(
            logbook=Logbook(self._pool, mission),
            runs=Runs(self._pool, mission),
            anomalies=Anomalies(self._pool, mission),
            yamcs=self._scenario_yamcs,
            yamcs_changes=YamcsChanges(self._pool, mission),
            now=self._scenario_now,
            flight_dynamics=self._scenario_flight_dynamics,
        )

    def logbook_of(self, mission: str) -> Logbook:
        """Return `mission`'s Logbook to read, or with `fleet` every spacecraft's as one."""
        if mission == FLEET:
            return Logbook(self._pool, reads=self._fleet.live_missions())
        return self.of(mission).logbook

    def anomalies_of(self, mission: str) -> Anomalies:
        """Return `mission`'s Anomalies to read, or with `fleet` every spacecraft's as one."""
        if mission == FLEET:
            return Anomalies(self._pool, reads=self._fleet.live_missions())
        return self.of(mission).anomalies

    def yamcs_changes_of(self, mission: str) -> YamcsChanges:
        """Return who changed what in `mission`'s Yamcs, or with `fleet` every spacecraft's."""
        if mission == FLEET:
            return YamcsChanges(self._pool, reads=self._fleet.live_missions())
        return self.of(mission).yamcs_changes

    def _of_spacecraft(self, mission: str, *, writing: bool) -> MissionRecords:
        """Return an added spacecraft's records; writing to a retired one's is refused."""
        spacecraft = self._fleet.of_mission(mission)
        if spacecraft is None and self._services_of is not None and not self._fleet.is_known:
            raise HTTPException(503, "Flight Dynamics isn't responding, so the fleet isn't known.")
        if spacecraft is None or self._services_of is None:
            raise HTTPException(404, f"There is no mission {mission}")
        if writing and spacecraft.retired_at is not None:
            raise HTTPException(409, f"{spacecraft.name} is retired. Its records don't change.")
        services = self._services_of(spacecraft)
        return MissionRecords(
            logbook=Logbook(self._pool, mission),
            runs=Runs(self._pool, mission),
            anomalies=Anomalies(self._pool, mission),
            yamcs=services.yamcs,
            yamcs_changes=YamcsChanges(self._pool, mission),
            now=self._live.now,
            flight_dynamics=services.flight_dynamics,
            model=spacecraft.model,
            has_imager=spacecraft.has_imager,
        )

    def _scenario_now(self) -> datetime:
        try:
            return self._runner.scenario_now()
        except ServicesDown as down:
            raise HTTPException(503, str(down)) from None
