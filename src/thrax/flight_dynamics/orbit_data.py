"""Keeping BALKAN-2's element set current without ever breaking CelesTrak's rate limit."""

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from thrax.astro.propagation import Orbit
from thrax.element_sets.store import ElementSetStore, FetchAttempt, StoredElementSet
from thrax.flight_dynamics.celestrak import CelesTrakSource, CelesTrakUnavailable

FETCH_WINDOW = timedelta(hours=2)
"""CelesTrak updates every 2 hours; more than one request per update returns HTTP 403."""

WARNING_AGE = timedelta(days=3)
ALARM_AGE = timedelta(days=7)

logger = logging.getLogger(__name__)

type Staleness = Literal["nominal", "warning", "alarm"]
"""How far to trust predictions from an element set: by its age, past 3 and 7 days."""


def is_fetch_due(last_attempt: FetchAttempt | None, now: datetime) -> bool:
    """Return whether a fetch is allowed: once per window from the last attempt, good or bad."""
    return last_attempt is None or now >= last_attempt.at + FETCH_WINDOW


def next_fetch_at(last_attempt: FetchAttempt | None, now: datetime) -> datetime:
    """Return the earliest time the next fetch is allowed, which is never before now."""
    return now if last_attempt is None else max(now, last_attempt.at + FETCH_WINDOW)


def staleness(age: timedelta) -> Staleness:
    """Return how far to trust predictions from an element set this old."""
    if age > ALARM_AGE:
        return "alarm"
    if age > WARNING_AGE:
        return "warning"
    return "nominal"


@dataclass(frozen=True)
class CurrentOrbit:
    """The newest stored element set and its SGP4 orbit, always swapped together."""

    element_set: StoredElementSet
    orbit: Orbit


def _current_orbit(element_set: StoredElementSet | None) -> CurrentOrbit | None:
    return CurrentOrbit(element_set, Orbit(element_set.element_set)) if element_set else None


class OrbitData:
    """The newest element set and its orbit, refreshed from CelesTrak when the policy allows."""

    def __init__(self, *, celestrak: CelesTrakSource | None, store: ElementSetStore) -> None:
        """Start from whatever the store already holds; with no `celestrak`, never fetch."""
        self._celestrak = celestrak
        self._store = store
        self._refreshing = threading.Lock()
        self._current = _current_orbit(store.newest())
        # Kept in memory too, so the rate limit holds even when the store can't be written.
        self._last_attempt = store.last_attempt()

    @property
    def current(self) -> CurrentOrbit | None:
        """The newest element set and its orbit, or None before the first one arrives."""
        return self._current

    def last_attempt(self) -> FetchAttempt | None:
        """The last request to CelesTrak."""
        return self._last_attempt

    def fly(self, element_set: StoredElementSet) -> None:
        """Predict from `element_set` alone from now on: a Scenario run's recorded one.

        It isn't stored, so the store keeps only what CelesTrak gave.
        """
        with self._refreshing:
            self._current = _current_orbit(element_set)

    def refresh_if_due(self, now: datetime) -> None:
        """Fetch from CelesTrak if the policy allows it now, and keep a new epoch.

        Raises OSError when the element set can't be stored; the attempt still counts.
        """
        with self._refreshing:
            if self._celestrak is None or not is_fetch_due(self._last_attempt, now):
                return
            try:
                element_set = self._celestrak.fetch()
            except CelesTrakUnavailable as error:
                self._record(FetchAttempt(at=now, outcome="failure", message=str(error)))
                return
            try:
                is_new = self._store.add(
                    element_set, fetched_at=now, source_url=self._celestrak.url
                )
            except OSError as error:
                message = f"Couldn't store the element set: {error}"
                self._record(FetchAttempt(at=now, outcome="failure", message=message))
                raise
            message = "New element set stored" if is_new else "Epoch already stored"
            self._record(FetchAttempt(at=now, outcome="success", message=message))
            if is_new:
                self._current = _current_orbit(self._store.newest())

    def _record(self, attempt: FetchAttempt) -> None:
        self._last_attempt = attempt
        try:
            self._store.record_attempt(attempt)
        except OSError:
            # The in-memory record still enforces the limit until the next restart.
            logger.exception("Couldn't save the fetch attempt")
