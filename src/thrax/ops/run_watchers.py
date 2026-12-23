"""One mission's watchers: a Scenario run's, or those of a spacecraft added to the fleet.

They write the mission's Pass, Command, Mode and alarm entries in its own Logbook, timed on its
clock, and post its events to its own Yamcs instance. BALKAN-2-SIM's Live watchers never stop.
"""

import logging
from collections.abc import Callable
from datetime import datetime

from thrax.ops.alarm_entries import AlarmWatcher
from thrax.ops.automatic_passes import AutomaticPassWatcher
from thrax.ops.cloud_cover import CloudCoverCache, CloudCoverSource, CloudCoverWatcher
from thrax.ops.command_entries import CommandWatcher
from thrax.ops.event_alarms import EventWatcher
from thrax.ops.flight_dynamics_client import FlightDynamicsSource
from thrax.ops.images import DownlinkResumer, Images, ImageWatcher
from thrax.ops.imaging_plans import CaptureWatcher, ImagingPlanStore
from thrax.ops.logbook import Logbook
from thrax.ops.mode_entries import ModeWatcher
from thrax.ops.offset_watcher import OffsetWatcher
from thrax.ops.pass_entries import PassWatcher
from thrax.ops.stations_client import StationsSource
from thrax.ops.yamcs_changes import YamcsChanges
from thrax.ops.yamcs_client import YamcsSource

logger = logging.getLogger(__name__)


class RunWatchers:
    """One mission's watchers, made fresh for each so none carries another's state."""

    def __init__(
        self,
        mission: str,
        logbook: Logbook,
        *,
        stations: StationsSource,
        flight_dynamics: FlightDynamicsSource,
        yamcs: YamcsSource,
        yamcs_changes: YamcsChanges,
        now: Callable[[], datetime],
        images: Images,
        plans: ImagingPlanStore,
        cloud_cover: tuple[CloudCoverCache, CloudCoverSource, Callable[[], datetime]] | None,
        automatic_passes: AutomaticPassWatcher | None,
    ) -> None:
        """Watch `mission`'s services, writing to its `logbook`, `images` and `plans`.

        `cloud_cover` is the cache, Open-Meteo and the wall clock its Images' weather comes from;
        None leaves their cloud cover unknown. `automatic_passes` is a Live spacecraft's; a
        Scenario run has none.
        """
        self.mission = mission
        passes = PassWatcher(stations, logbook)
        events = EventWatcher(stations, flight_dynamics, yamcs, now)
        self._checks: list[Callable[[], None]] = [
            passes.check_contact,
            passes.check_passes,
            CommandWatcher(yamcs, logbook, now, yamcs_changes).check,
            ModeWatcher(yamcs, logbook, now).check,
            AlarmWatcher(yamcs, logbook, now, yamcs_changes).check,
            events.check_stations,
            events.check_commands,
            events.check_element_set,
            OffsetWatcher(yamcs).check,
            ImageWatcher(yamcs, images, now).check,
            CaptureWatcher(plans, images, now).check,
            DownlinkResumer(yamcs, stations, now, mission).check,
        ]
        if cloud_cover is not None:
            self._checks.append(CloudCoverWatcher(images, *cloud_cover).check)
        if automatic_passes is not None:
            self._checks.append(automatic_passes.check)

    def check(self) -> None:
        """Run every check once; one that fails is logged and the rest still run."""
        for check in self._checks:
            try:
                check()
            except Exception:
                logger.exception(
                    "A check of mission %s failed; it runs again next time", self.mission
                )
