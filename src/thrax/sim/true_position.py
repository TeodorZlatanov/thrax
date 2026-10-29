"""BALKAN-2-SIM's true position: the Real Counterpart's newest element set, propagated by SGP4."""

import logging
from datetime import datetime, timedelta

from thrax.astro.propagation import Orbit
from thrax.element_sets.store import ElementSetStore

RECHECK_EVERY = timedelta(minutes=1)

logger = logging.getLogger(__name__)


class TruePosition:
    """The orbit the Simulator flies: the newest element set Flight Dynamics has stored.

    The Simulator only reads the store. It looks for a newer element set once a minute, so a
    fresh one from CelesTrak takes over within a minute of arriving.
    """

    def __init__(self, store: ElementSetStore, *, recheck_every: timedelta = RECHECK_EVERY) -> None:
        """Read element sets from `store`."""
        self._store = store
        self._recheck_every = recheck_every
        self._orbit: Orbit | None = None
        self._epoch: datetime | None = None
        self._checked_at: datetime | None = None

    def orbit(self, now: datetime) -> Orbit | None:
        """Return the orbit to fly at `now`, or None before any element set has been stored."""
        if self._checked_at is None or now - self._checked_at >= self._recheck_every:
            self._checked_at = now
            newest = self._store.newest()
            if newest is not None and newest.epoch != self._epoch:
                self._orbit = Orbit(newest.element_set)
                self._epoch = newest.epoch
                logger.info("Flying the element set of epoch %s", newest.epoch.isoformat())
        return self._orbit
