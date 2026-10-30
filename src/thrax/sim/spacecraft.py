"""BALKAN-2-SIM as the Simulator flies it: the true position and the onboard power state."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime

from thrax.astro.eclipse import Eclipse, find_eclipses, shadow
from thrax.astro.propagation import PropagationError, TemeState
from thrax.astro.sun import sun_position
from thrax.sim.onboard_state import OnboardState
from thrax.sim.power import (
    NOMINAL,
    Loads,
    PowerFigures,
    PowerReadings,
    advance_through,
    readings,
)
from thrax.sim.true_position import TruePosition

logger = logging.getLogger(__name__)


class Spacecraft:
    """The simulated spacecraft, moved forward in time by `advance_to`.

    The battery is advanced over the eclipses between the last time and now, whether that is one
    second or the hours the platform was off, so the live and catch-up paths are the same.
    """

    def __init__(
        self, state: OnboardState, *, figures: PowerFigures, true_position: TruePosition
    ) -> None:
        """Start from `state`, as loaded from disk or fresh."""
        self._state = state
        self._figures = figures
        self._true_position = true_position
        self._loads = NOMINAL

    def switch(self, loads: Loads) -> None:
        """Take the Onboard Software's switches; they apply from the last `advance_to` on."""
        self._loads = loads

    @property
    def state(self) -> OnboardState:
        """The onboard state as of the last `advance_to`."""
        return self._state

    def true_state(self, utc: datetime) -> TemeState | None:
        """Return the TEME position and velocity, or None with no element set or when SGP4 fails."""
        orbit = self._true_position.orbit(utc)
        if orbit is None:
            return None
        try:
            return orbit.state_at(utc)
        except PropagationError:
            logger.exception("Can't propagate to %s", utc.isoformat())
            return None

    def eclipses_between(self, start: datetime, end: datetime) -> list[Eclipse] | None:
        """Return the eclipses between `start` and `end`; None without an orbit or a propagation."""
        orbit = self._true_position.orbit(end)
        if orbit is None:
            return None
        try:
            return find_eclipses(orbit, start=start, end=end)
        except PropagationError:
            logger.exception("Can't propagate between %s and %s", start, end)
            return None

    def advance_to(self, now: datetime, *, eclipses: Sequence[Eclipse] | None = None) -> None:
        """Bring the battery forward to `now`; without an orbit, it holds its energy.

        `eclipses`, when given, are ones found already over a span that covers this one, so a
        catch-up through hours of steps searches for them only once.
        """
        start = self._state.at
        if now <= start:
            return
        orbit = self._true_position.orbit(now)
        energy_wh = self._state.energy_wh
        if orbit is not None:
            try:
                if eclipses is None:
                    eclipses = find_eclipses(orbit, start=start, end=now)
                eclipses = [e for e in eclipses if e.exit > start and e.entry < now]
                energy_wh = advance_through(
                    energy_wh,
                    self._figures,
                    start=start,
                    end=now,
                    eclipses=eclipses,
                    loads=self._loads,
                )
            except PropagationError:
                logger.exception("Can't propagate between %s and %s", start, now)
        self._state = replace(self._state, energy_wh=energy_wh, at=now)

    def power_readings(self) -> PowerReadings:
        """Return the power sensors' readings at the time of the last `advance_to`.

        Without a position the spacecraft can't tell sunlight from eclipse, and reads as sunlit.
        """
        utc = self._state.at
        true_state = self.true_state(utc)
        sunlit = (
            true_state is None or not shadow(true_state.position_km, sun_position(utc)).in_eclipse
        )
        return readings(self._state.energy_wh, self._figures, sunlit=sunlit, loads=self._loads)

    def count_downlink(self, packets: int, *, dumped: bool = False) -> None:
        """Count one Frame sent, carrying `packets` packets; `dumped` for the dump channel's."""
        self._state = replace(
            self._state,
            frames_sent=self._state.frames_sent + 1,
            dump_frames_sent=self._state.dump_frames_sent + int(dumped),
            packets_sent=self._state.packets_sent + packets,
        )
