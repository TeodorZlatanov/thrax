"""What the ops service does for each spacecraft added beside BALKAN-2-SIM.

It keeps the spacecraft's Yamcs instance running and its records written, for as long as it flies.
"""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel

from thrax.fleet.registry import MOST_FLYING, FleetSpacecraft, flying
from thrax.ops.fleet_client import KnownFleet, others
from thrax.ops.run_watchers import RunWatchers
from thrax.ops.spacecraft_instances import InstanceUnavailable, SpacecraftInstances

logger = logging.getLogger(__name__)


class InstanceStatus(BaseModel):
    """Whether a spacecraft's Yamcs instance is up, and what is in the way when it isn't."""

    norad_id: int
    ready: bool
    problem: str | None


class FleetWatchers:
    """Every added spacecraft's Yamcs instance and watchers."""

    def __init__(
        self,
        fleet: KnownFleet,
        instances: SpacecraftInstances,
        watch: Callable[[FleetSpacecraft], RunWatchers],
    ) -> None:
        """Follow `fleet`, keeping its `instances`, with the watchers `watch` makes for each."""
        self._fleet = fleet
        self._instances = instances
        self._watch = watch
        self._watchers: dict[int, RunWatchers] = {}
        self._statuses: dict[int, InstanceStatus] = {}

    def check(self) -> None:
        """Bring every spacecraft's instance to where it should be, then run its watchers once."""
        added = others(self._fleet.refresh())
        wanted = {each.norad_id: each for each in flying(added)}
        for norad_id in set(self._watchers) - set(wanted):
            del self._watchers[norad_id]
        for norad_id in set(self._statuses) - set(wanted):
            del self._statuses[norad_id]
        for retired in (each for each in added if each.norad_id not in wanted):
            try:
                self._instances.keep_stopped(retired)
            except InstanceUnavailable as error:
                logger.warning("%s's Yamcs instance isn't stopped yet: %s", retired.name, error)
        if not wanted:
            return
        # Side by side, so one spacecraft's slow archive doesn't hold up another's Passes.
        with ThreadPoolExecutor(MOST_FLYING, thread_name_prefix="spacecraft") as pool:
            list(pool.map(self._check_one, wanted.values()))

    def statuses(self) -> list[InstanceStatus]:
        """Return where each flying spacecraft's instance is, as of the last check."""
        return [status for _, status in sorted(dict(self._statuses).items())]

    def _check_one(self, spacecraft: FleetSpacecraft) -> None:
        problem = None
        try:
            running = self._instances.keep_running(spacecraft)
        except InstanceUnavailable as error:
            logger.warning("%s's Yamcs instance isn't up: %s", spacecraft.name, error)
            running, problem = False, str(error)
        self._statuses[spacecraft.norad_id] = InstanceStatus(
            norad_id=spacecraft.norad_id, ready=running, problem=problem
        )
        if not running:
            return
        if spacecraft.norad_id not in self._watchers:
            self._watchers[spacecraft.norad_id] = self._watch(spacecraft)
        self._watchers[spacecraft.norad_id].check()
