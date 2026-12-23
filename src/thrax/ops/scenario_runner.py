"""Running a Scenario: starting it on the Scenario services, watching its clock, and ending it.

`ops` keeps the truth of a run in PostgreSQL and drives the Scenario services; the run itself
flies in the Scenario Simulator, which goes on if `ops` restarts, so the run carries on too.
"""

import logging
import random
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Literal, NoReturn

from thrax.made_by import MadeBy
from thrax.ops.scenario_runs import (
    EndedBy,
    RunFault,
    RunInProgress,
    RunScenario,
    ScenarioRun,
    ScenarioRuns,
)
from thrax.ops.scenario_services import ScenarioServiceError, ScenarioServices, SimulatorClock
from thrax.ops.scenarios import FaultChoice, FaultEntry, Scenario

SERVICES_DOWN = "The Scenario services aren't responding. Start them with ./manage.py up."
# Flight Dynamics predicts a day ahead and rechecks every few minutes; a look this often catches a
# new prediction long before the Pass it adds, even at 60x.
WINDOWS_EVERY = timedelta(seconds=10)

logger = logging.getLogger(__name__)


class ServicesDown(Exception):
    """A Scenario service didn't answer, so nothing started."""


class NoRun(Exception):
    """No run is active."""


class AlreadyRevealed(Exception):
    """The run's truth was revealed already."""


class NotInjected(Exception):
    """The Fault isn't one the Instructor injected, or the run has no such Fault."""


class NoScenarioServices:
    """No Scenario services at all: every call fails, as when they aren't running."""

    def _fail(self) -> NoReturn:
        raise ScenarioServiceError("No Scenario services")

    def clear_archive(self) -> None:
        """Fail."""
        self._fail()

    def load(self, start: dict) -> None:
        """Fail."""
        self._fail()

    def set_yamcs_time(self, scenario_time: datetime, speed: int) -> None:
        """Fail."""
        self._fail()

    def set_clock(self, *, speed: int, paused: bool) -> None:
        """Fail."""
        self._fail()

    def clock(self) -> SimulatorClock | None:
        """Fail."""
        self._fail()

    def predicted_windows(self) -> list[tuple[datetime, datetime]] | None:
        """Fail."""
        self._fail()

    def set_windows(self, windows: list[tuple[datetime, datetime]]) -> None:
        """Fail."""
        self._fail()

    def schedule_faults(self, faults: list[dict]) -> None:
        """Fail."""
        self._fail()

    def inject_fault(self, fault_id: int, fault: dict) -> datetime:
        """Fail."""
        self._fail()

    def clear_fault(self, fault_id: int, fault: dict) -> datetime:
        """Fail."""
        self._fail()

    def end(self) -> None:
        """Fail."""
        self._fail()


TRANSACTIONS_PER_RUN = 100_000
"""Each run's File Downlinks number their CFDP transactions from a block of its own, so the
thrax-scenario instance, which keeps every run's transfers, can tell one run's from another's."""


def first_transaction(run_id: int) -> int:
    """The first CFDP transaction number of run `run_id`'s File Downlinks."""
    return run_id * TRANSACTIONS_PER_RUN


def start_payload(scenario: Scenario) -> dict:
    """The start the Scenario services load, from a runnable Scenario."""
    start = scenario.start
    assert start is not None
    return {
        "epoch": start.epoch.isoformat(),
        "element_set": start.element_set,
        "element_set_fetched_at": start.element_set_fetched_at.isoformat(),
        "element_set_source": start.element_set_source,
        "state_of_charge_pct": start.state_of_charge_pct,
        "mode": start.mode,
        "adcs_mode": start.adcs_mode,
        "heater": start.heater,
    }


def draw_faults(
    entries: list[FaultEntry], epoch: datetime, draws: random.Random
) -> list[tuple[FaultChoice, datetime]]:
    """Draw each entry's Fault and its onset, uniform over its window, to a whole second."""
    drawn = []
    for entry in entries:
        choice = draws.choice(entry.choices)
        seconds = draws.uniform(entry.from_hours * 3600, entry.to_hours * 3600)
        drawn.append((choice, epoch + timedelta(seconds=round(seconds))))
    return drawn


class ScenarioRunner:
    """Starts, watches and ends runs; the only caller of the Scenario services' controls."""

    def __init__(
        self,
        runs: ScenarioRuns,
        services: ScenarioServices,
        *,
        real_now=lambda: datetime.now(UTC),
        draws: random.Random | None = None,
        on_end: Callable[[ScenarioRun], None] = lambda _: None,
    ) -> None:
        """Record runs in `runs`, drive `services`, and time actions by `real_now`'s real UTC.

        `draws` picks each run's Faults and onsets; tests seed it, production seeds from the
        system. `on_end` is told of each run that ends, however it ended.
        """
        self._draws = draws or random.Random()
        self._on_end = on_end
        self._runs = runs
        self._services = services
        self._real_now = real_now
        self._last_clock: dict[int, datetime] = {}
        self._yamcs_speed: dict[int, int] = {}
        """The speed Yamcs's time was last set to, by run: changing it means setting Yamcs again."""
        self._windows: dict[int, list[tuple[datetime, datetime]]] = {}
        self._windows_checked_at: dict[int, datetime] = {}

    def start(
        self, scenario: Scenario, started_from: Literal["file", "live"], *, by: MadeBy | None
    ) -> ScenarioRun:
        """Clear the Scenario's archive, load the run and set Yamcs's time, then record it.

        Raises RunInProgress while another run is active, and ServicesDown, leaving the
        services idle, if any of them doesn't answer.
        """
        active = self._runs.active()
        if active is not None:
            raise RunInProgress(active)
        assert scenario.start is not None and scenario.version is not None
        assert scenario.length_hours is not None
        run_id = self._runs.reserve_id()
        payload = {**start_payload(scenario), "first_transaction": first_transaction(run_id)}
        drawn = [
            (self._runs.next_fault_id(), choice, onset)
            for choice, onset in draw_faults(
                scenario.fault_entries, scenario.start.epoch, self._draws
            )
        ]
        try:
            self._services.clear_archive()
            self._services.load(payload)
            self._services.schedule_faults(
                [
                    {"id": fault_id, "fault": choice.fault, "onset": onset.isoformat()}
                    for fault_id, choice, onset in drawn
                ]
            )
            self._services.set_yamcs_time(scenario.start.epoch, 1)
        except ScenarioServiceError as error:
            logger.warning("A run couldn't start: %s", error)
            with suppress(ScenarioServiceError):
                self._services.end()
            raise ServicesDown(SERVICES_DOWN) from error
        run = self._runs.start(
            run_id=run_id,
            scenario_id=scenario.id,
            scenario_version=scenario.version,
            scenario=RunScenario(
                title=scenario.title, length_hours=scenario.length_hours, start=payload
            ),
            started_from=started_from,
            started_at=self._real_now(),
            clock_start=scenario.start.epoch,
            by=by,
        )
        for fault_id, choice, onset in drawn:
            self._runs.add_fault(
                run.id,
                fault_id=fault_id,
                fault=choice.fault,
                recovered_when=choice.recovered_when.model_dump(),
                onset_at=onset,
                source="drawn",
                known_in_advance=False,
            )
        return run

    def end(self, ended_by: EndedBy, *, by: MadeBy | None = None) -> ScenarioRun:
        """End the active run, recording the Scenario time it reached; raises NoRun if none.

        `by` is the Instructor who ended it, None when it ended by itself.
        """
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
            run.id, "end", at=now, scenario_at=clock_end, detail={"ended_by": ended_by}, by=by
        )
        ended = self._runs.end(run.id, at=now, clock_end=clock_end, ended_by=ended_by)
        for kept in (self._last_clock, self._yamcs_speed, self._windows, self._windows_checked_at):
            kept.pop(run.id, None)
        if ended is None:
            raise NoRun
        logger.info("Run %s ended by %s at %s", run.id, ended_by, clock_end.isoformat())
        try:
            self._on_end(ended)
        except Exception:
            # The run has ended all the same; its debrief measures again when it is read.
            logger.exception("Run %s couldn't be measured at its end", run.id)
        return ended

    def set_clock(self, *, speed: int, paused: bool, by: MadeBy | None) -> ScenarioRun:
        """Pause, resume or change the active run's speed, keep Yamcs in step, and record it.

        Raises NoRun if none is active, and ServicesDown if its Simulator or Yamcs didn't answer.
        """
        run = self._runs.active()
        if run is None:
            raise NoRun
        try:
            self._services.set_clock(speed=speed, paused=paused)
            clock = self._services.clock()
            if clock is None:
                raise ScenarioServiceError("The Scenario Simulator is idle")
            self._services.set_yamcs_time(clock.utc, clock.speed_in_force)
        except ScenarioServiceError as error:
            raise ServicesDown(SERVICES_DOWN) from error
        self._yamcs_speed[run.id] = clock.speed_in_force
        self._runs.record_action(
            run.id,
            "clock",
            at=self._real_now(),
            scenario_at=clock.utc,
            detail={"speed": speed, "paused": paused},
            by=by,
        )
        return run

    def inject(self, fault: dict, *, by: MadeBy | None) -> RunFault:
        """Bring a Fault into the active run now, known in advance, and record it.

        Raises NoRun, or ServicesDown when the Simulator didn't take it, so nothing is recorded.
        """
        run = self._runs.active()
        if run is None:
            raise NoRun

        fault_id = self._runs.next_fault_id()
        try:
            onset = self._services.inject_fault(fault_id, fault)
        except ScenarioServiceError as error:
            raise ServicesDown(SERVICES_DOWN) from error
        self._runs.record_action(
            run.id, "inject", at=self._real_now(), scenario_at=onset, detail=fault, by=by
        )
        return self._runs.add_fault(
            run.id,
            fault_id=fault_id,
            fault=fault,
            recovered_when=None,
            onset_at=onset,
            source="injected",
            known_in_advance=True,
        )

    def clear(self, fault_id: int, *, by: MadeBy | None) -> RunFault:
        """End an injected Fault of the active run now, and record it.

        Raises NoRun, NotInjected for a drawn or unknown Fault, or ServicesDown.
        """
        run = self._runs.active()
        if run is None:
            raise NoRun
        fault = next((each for each in self._runs.faults(run.id) if each.id == fault_id), None)
        if fault is None or fault.source != "injected" or fault.cleared_at is not None:
            raise NotInjected
        try:
            at = self._services.clear_fault(fault_id, fault.fault)
        except ScenarioServiceError as error:
            raise ServicesDown(SERVICES_DOWN) from error
        self._runs.record_action(
            run.id,
            "clear",
            at=self._real_now(),
            scenario_at=at,
            detail={"fault": fault_id},
            by=by,
        )
        cleared = self._runs.clear_fault(run.id, fault_id, at)
        if cleared is None:
            raise NotInjected
        return cleared

    def reveal(self, *, by: MadeBy | None) -> list[RunFault]:
        """Show the active run's drawn Faults, recording when; they count as known in advance.

        Raises NoRun, AlreadyRevealed, or ServicesDown when the run's clock can't be read.
        """
        run = self._runs.active()
        if run is None:
            raise NoRun
        if self._runs.revealed(run.id):
            raise AlreadyRevealed
        at = self.scenario_now()
        self._runs.record_action(
            run.id, "reveal", at=self._real_now(), scenario_at=at, detail={}, by=by
        )
        self._runs.mark_drawn_known(run.id)
        return self._runs.faults(run.id)

    def scenario_now(self) -> datetime:
        """Return the active run's Scenario time; raises ServicesDown if its clock can't be read."""
        try:
            clock = self._services.clock()
        except ScenarioServiceError as error:
            raise ServicesDown(SERVICES_DOWN) from error
        if clock is None:
            raise ServicesDown(SERVICES_DOWN)
        return clock.utc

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
        self._keep_yamcs_in_step(run.id, clock)
        self._give_windows(run.id)
        planned_end = run.clock_start + timedelta(hours=run.scenario.length_hours)
        if clock.utc >= planned_end:
            self.end("plan")

    def _keep_yamcs_in_step(self, run_id: int, clock: SimulatorClock) -> None:
        """Set Yamcs's time again when a Pass, a pause or a speed changed the run's speed."""
        if self._yamcs_speed.get(run_id, 1) == clock.speed_in_force:
            return
        try:
            self._services.set_yamcs_time(clock.utc, clock.speed_in_force)
        except ScenarioServiceError as error:
            logger.warning("Yamcs's time couldn't follow the run: %s", error)
            return
        self._yamcs_speed[run_id] = clock.speed_in_force

    def _give_windows(self, run_id: int) -> None:
        """Give the Simulator the predicted Passes when they change, looking every so often."""
        now = self._real_now()
        checked = self._windows_checked_at.get(run_id)
        if checked is not None and now - checked < WINDOWS_EVERY:
            return
        try:
            windows = self._services.predicted_windows()
            # Until the first prediction is in, look again at every watch.
            if windows is None:
                return
            self._windows_checked_at[run_id] = now
            if windows == self._windows.get(run_id):
                return
            self._services.set_windows(windows)
        except ScenarioServiceError as error:
            logger.warning("The run's Pass windows couldn't be given: %s", error)
            return
        self._windows[run_id] = windows
