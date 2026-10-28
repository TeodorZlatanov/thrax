"""Narrowing down the time a smooth quantity crosses zero, shared by pass and eclipse finding."""

from collections.abc import Callable
from datetime import datetime

PRECISION_S = 0.1


def crossing(low: datetime, high: datetime, height: Callable[[datetime], float]) -> datetime:
    """Return the time within 0.1 s where `height` changes sign between `low` and `high`."""
    rising = height(low) <= 0
    while (high - low).total_seconds() > PRECISION_S:
        middle = low + (high - low) / 2
        if (height(middle) <= 0) == rising:
            low = middle
        else:
            high = middle
    return low + (high - low) / 2
