import random

import numpy as np
import pytest

from thrax.astro.trend import Line, crossing_time, least_squares_line


def test_the_line_matches_numpys_least_squares_fit():
    rng = random.Random(17)
    times = [rng.uniform(0, 50_000) for _ in range(12)]
    values = [80 - 0.0004 * t + rng.gauss(0, 1.5) for t in times]

    line = least_squares_line(times, values)

    slope, intercept = np.polyfit(times, values, 1)
    assert line.slope == pytest.approx(slope, rel=1e-9)
    assert line.intercept == pytest.approx(intercept, rel=1e-9)


def test_three_points_worked_by_hand():
    # x̄ = 1 and ȳ = 136/3; Σ(x - x̄)(y - ȳ) = -9 and Σ(x - x̄)² = 2, so the slope is -4.5 and
    # the intercept 136/3 + 4.5 = 49.833. It reaches 20 at (20 - 49.833) / -4.5 = 6.630.
    line = least_squares_line([0, 1, 2], [50, 45, 41])

    assert line.slope == pytest.approx(-4.5)
    assert line.intercept == pytest.approx(49.833, abs=0.001)
    assert crossing_time(line, 20) == pytest.approx(6.630, abs=0.001)


def test_a_line_that_never_falls_to_the_level_has_no_crossing():
    assert crossing_time(Line(slope=0.5, intercept=60), 20) is None
    assert crossing_time(Line(slope=0.0, intercept=60), 20) is None


def test_a_line_already_below_the_level_crossed_it_in_the_past():
    assert crossing_time(Line(slope=-1, intercept=15), 20) == pytest.approx(-5)


def test_a_fit_needs_two_different_times():
    with pytest.raises(ValueError, match="two different times"):
        least_squares_line([3, 3], [50, 45])
    with pytest.raises(ValueError, match="as many values as times"):
        least_squares_line([0, 1], [50])


def test_the_worked_example_reaches_20_percent_after_19_point_98_hours():
    # The six orbit averages of docs/notes/time-to-limit.md, flown in NADIR from a full battery.
    times_h = [0.789, 2.366, 3.944, 5.522, 7.099, 8.677]
    averages = [96.97, 89.05, 83.20, 77.21, 71.16, 65.11]

    line = least_squares_line(times_h, averages)

    assert line.slope == pytest.approx(-3.9654, abs=0.0001)
    assert line.intercept == pytest.approx(99.218, abs=0.001)
    assert crossing_time(line, 20) == pytest.approx(19.977, abs=0.001)
