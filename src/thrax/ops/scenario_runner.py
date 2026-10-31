"""Running a Scenario: starting it on the Scenario services, watching its clock, and ending it.

`ops` keeps the truth of a run in PostgreSQL and drives the Scenario services; the run itself
flies in the Scenario Simulator, which goes on if `ops` restarts, so the run carries on too.
"""

import logging
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Literal

from thrax.ops.scenario_runs import EndedBy, RunInProgress, RunScenario, ScenarioRun, ScenarioRuns
from thrax.ops.scenario_services import ScenarioServiceError, ScenarioServices
from thrax.ops.scenarios import Scenario

SERVICES_DOWN = "The Scenario services aren't responding. Start them with ./manage.py up."

logger = logging.getLogger(__name__)


class ServicesDown(Exception):
    """A Scenario service didn't answer, so nothing started."""


class NoRun(Exception):
    """No run is active."""


class NoScenarioServices:
    """No Scenario services at all: every call fails, as when they aren't running."""

    def _fail(self, *_: object, **__: object) -> None:
        raise ScenarioServiceError("No Scenario services")

    clear_archive = load = set_yamcs_time = set_clock = clock = end = _fail


def start_payload(scenario: Scenario) -> dict:
    """The start the Scenario services load, from a runnable Scenario."""
    start = scenario.start
    assert start is not None
    return {
        "epoch": start.epoch.isoformat(),
        "element_set": start.element_set,
        "element_set_fetched_at": start.element_set_fetched_at.isoformat(),
        "element_set_source": f"operations/scenarios/element-sets/{start.element_set_file}",
        "state_of_charge_pct": start.state_of_charge_pct,
        "mode": start.mode,
        "adcs_mode": start.adcs_mode,
        "heater": start.heater,
    }


class ScenarioRunner:
    """Starts, watches and ends runs; the only caller of the Scenario services' controls."""

    def __init__(
        self,
        runs: ScenarioRuns,
        services: ScenarioServices,
        *,
        real_now=lambda: datetime.now(UTC),
    ) -> None:
        """Record runs in `runs`, drive `services`, and time actions by `real_now`'s real UTC."""
        self._runs = runs
        self._services = services
        self._real_now = real_now
        self._last_clock: dict[int, datetime] = {}

    def start(self, scenario: Scenario, started_from: Literal["file", "live"]) -> ScenarioRun:
        """Clear the Scenario's archive, load the run and set Yamcs's time, then record it.

        Raises RunInProgress while another run is active, and ServicesDown, leaving the
        services idle, if any of them doesn't answer.
        """
        active = self._runs.active()
        if active is not None:
            raise RunInProgress(active)
        assert scenario.start is not None and scenario.version is not None
        assert scenario.length_hours is not None
        payload = start_payload(scenario)
        try:
            self._services.clear_archive()
            self._services.load(payload)
            self._services.set_yamcs_time(scenario.start.epoch, 1)
        except ScenarioServiceError as error:
            logger.warning("A run couldn't start: %s", error)
            with suppress(ScenarioServiceError):
                self._services.end()
            raise ServicesDown(SERVICES_DOWN) from error
        return self._runs.start(
            scenario_id=scenario.id,
            scenario_version=scenario.version,
            scenario=RunScenario(
                title=scenario.title, length_hours=scenario.length_hours, start=payload
            ),
            started_from=started_from,
            started_at=self._real_now(),
            clock_start=scenario.start.epoch,
        )

    def end(self, ended_by: EndedBy) -> ScenarioRun:
        """End the active run, recording the Scenario time it reached; raises NoRun if none."""
        run = self._runs.active()
        if run is None:
            raise NoRun
        clock_end = self._last_clock.get(run.id, run.clock_start)
        if ended_by != "restart":
            try:
                clock = self._services.clock()
                if clock is not None:
                    clock_end = clock.utc
                self._services.end()
            except ScenarioServiceError as error:
                # The run ends in the record all the same; the Simulator is idled at the next start.
                logger.warning("The Scenario Simulator didn't take the end: %s", error)
        now = self._real_now()
        self._runs.record_action(
            run.id, "end", at=now, scenario_at=clock_end, detail={"ended_by": ended_by}
        )
        ended = self._runs.end(run.id, at=now, clock_end=clock_end, ended_by=ended_by)
        self._last_clock.pop(run.id, None)
        if ended is None:
            raise NoRun
        logger.info("Run %s ended by %s at %s", run.id, ended_by, clock_end.isoformat())
        return ended

    def watch(self) -> None:
        """Look at the active run's clock once: end it at its planned length, or if it was lost."""
        run = self._runs.active()
        if run is None:
            return
        try:
            clock = self._services.clock()
        except ScenarioServiceError:
            # Not answering isn't the same as idle: the run may still be flying. Look again later.
            return
        if clock is None:
            self.end("restart")
            return
        self._last_clock[run.id] = clock.utc
        planned_end = run.clock_start + timedelta(hours=run.scenario.length_hours)
        if clock.utc >= planned_end:
            self.end("plan")
