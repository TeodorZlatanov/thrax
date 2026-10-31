"""A Scenario run's Sim Clock: paused, or at 1x, 10x or 60x, and held at 1x through every Pass."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

type Speed = int
"""Scenario seconds per real second: 1, 10 or 60."""


@dataclass(frozen=True)
class PassWindow:
    """A Pass's AOS and LOS on the Scenario clock, as Flight Dynamics predicts them."""

    aos: datetime
    los: datetime


@dataclass(frozen=True)
class ClockSetting:
    """The clock now: the speed the Instructor chose, the speed in force, and why they differ."""

    utc: datetime
    speed: Speed
    speed_in_force: int
    """0 while paused, 1 while a Pass holds the clock, the chosen speed otherwise."""
    paused: bool
    held: bool
    """Whether a Pass holds the clock at 1x; true only while it runs faster otherwise."""


class ScenarioClock:
    """The run's clock, read from real time since its anchor.

    The clock keeps an anchor, a real time and the Scenario time it showed then, and moves the
    anchor at every change. Between changes it walks forward from the anchor: at the chosen speed
    outside the Pass windows, and at 1x inside them, so a Pass begins at its AOS exactly, however
    late in real time a reader asks.
    """

    def __init__(self, epoch: datetime, *, real_now: Callable[[], datetime]) -> None:
        """Start at `epoch`, at 1x, reading real UTC from `real_now`."""
        self._real_now = real_now
        self._anchor_real = real_now()
        self._anchor = epoch
        self._speed: Speed = 1
        self._paused = False
        self._windows: tuple[PassWindow, ...] = ()

    def now(self) -> datetime:
        """Return the current Scenario time."""
        real_s = (self._real_now() - self._anchor_real).total_seconds()
        return self._advance(self._anchor, real_s)

    def set(self, *, speed: Speed, paused: bool) -> None:
        """Pause, resume, or change the chosen speed from now on."""
        self._move_anchor()
        self._speed = speed
        self._paused = paused

    def set_windows(self, windows: Iterable[PassWindow]) -> None:
        """Hold the clock at 1x through `windows` from now on."""
        self._move_anchor()
        self._windows = tuple(sorted(windows, key=lambda window: window.aos))

    def reading(self) -> ClockSetting:
        """Return the time and the speeds in force now."""
        now = self.now()
        in_pass = self._window_at(now) is not None
        speed_in_force = 0 if self._paused else 1 if in_pass else self._speed
        return ClockSetting(
            utc=now,
            speed=self._speed,
            speed_in_force=speed_in_force,
            paused=self._paused,
            held=in_pass and not self._paused and self._speed > 1,
        )

    def real_seconds_until(self, target: datetime) -> float | None:
        """Return the real seconds until the clock shows `target`; None while paused."""
        if self._paused:
            return None
        at = self.now()
        waited = 0.0
        for window in self._windows:
            if window.los <= at:
                continue
            if target <= window.aos:
                break
            if at < window.aos:
                waited += (window.aos - at).total_seconds() / self._speed
                at = window.aos
            in_pass = min(target, window.los)
            waited += (in_pass - at).total_seconds()
            at = in_pass
            if at >= target:
                return waited
        return waited + max(0.0, (target - at).total_seconds()) / self._speed

    def _move_anchor(self) -> None:
        self._anchor = self.now()
        self._anchor_real = self._real_now()

    def _window_at(self, at: datetime) -> PassWindow | None:
        return next((window for window in self._windows if window.aos <= at < window.los), None)

    def _advance(self, start: datetime, real_s: float) -> datetime:
        if self._paused:
            return start
        at = start
        remaining = real_s
        for window in self._windows:
            if window.los <= at:
                continue
            if at < window.aos:
                to_aos = (window.aos - at).total_seconds() / self._speed
                if remaining <= to_aos:
                    return at + timedelta(seconds=remaining * self._speed)
                remaining -= to_aos
                at = window.aos
            in_pass = (window.los - at).total_seconds()
            if remaining <= in_pass:
                return at + timedelta(seconds=remaining)
            remaining -= in_pass
            at = window.los
        return at + timedelta(seconds=remaining * self._speed)
