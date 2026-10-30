"""A straight-line trend and when it reaches a level: how an Operator times a draining battery.

The line is the ordinary least-squares fit, the one a calculator's linear regression gives, so a
prediction can be checked on paper from a handful of numbers.
"""

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Line:
    """`value = slope * time + intercept`, in the units of the points it was fitted to."""

    slope: float
    intercept: float


def least_squares_line(times: Sequence[float], values: Sequence[float]) -> Line:
    """Return the line through the points that minimises the sum of squared value errors.

    Raises ValueError when there aren't as many values as times, or fewer than two different
    times, through which no single line is the best.
    """
    if len(times) != len(values):
        raise ValueError("A fit needs as many values as times")
    count = len(times)
    mean_time = sum(times) / count if count else 0.0
    mean_value = sum(values) / count if count else 0.0
    spread = sum((t - mean_time) ** 2 for t in times)
    if spread == 0:
        raise ValueError("A fit needs two different times")
    covariance = sum((t - mean_time) * (v - mean_value) for t, v in zip(times, values, strict=True))
    slope = covariance / spread
    return Line(slope=slope, intercept=mean_value - slope * mean_time)


def crossing_time(line: Line, level: float) -> float | None:
    """Return the time `line` falls to `level`, or None when it never falls; it may be past."""
    if line.slope >= 0:
        return None
    return (level - line.intercept) / line.slope
