"""Lets a test wait for a watcher's check to end, instead of for a fixed time."""

import time
from typing import Any

import pytest

GIVE_UP_AFTER_S = 10.0


class WatchedChecks:
    """Counts the checks of a watcher class as they begin and end."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, watcher: type, check: str) -> None:
        """Count each call of `watcher`'s method `check`, in every app built from now on."""
        self._name = f"{watcher.__name__}.{check}"
        self._begun = 0
        self._ended = 0
        original = getattr(watcher, check)

        def counted(watching: Any) -> None:
            self._begun += 1
            try:
                original(watching)
            finally:
                self._ended += 1

        monkeypatch.setattr(watcher, check, counted)

    def wait_for_one(self) -> None:
        """Wait until a check that began after now has ended.

        One already under way may have read its source before the test changed it.
        """
        enough = self._begun + 1
        deadline = time.monotonic() + GIVE_UP_AFTER_S
        while self._ended < enough:
            assert time.monotonic() < deadline, f"{self._name} never ran to its end"
            time.sleep(0.01)
