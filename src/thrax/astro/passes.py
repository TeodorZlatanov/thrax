"""Passes: when the spacecraft is above a ground station's elevation mask."""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from thrax.astro.frames import GeodeticPosition, teme_to_earth_fixed
from thrax.astro.look_angles import LookAngles, look_angles
from thrax.astro.propagation import Orbit
from thrax.astro.vector import Vector

SAMPLE_STEP = timedelta(seconds=30)
_PRECISION_S = 0.1
_GOLDEN = (math.sqrt(5) - 1) / 2


@dataclass(frozen=True)
class PassStation:
    """A station as pass finding needs it: where it is and the lowest elevation it can use."""

    position: GeodeticPosition
    elevation_mask_deg: float


@dataclass(frozen=True)
class Pass:
    """One pass over one station.

    A pass already above the mask when the search starts, or still above it when the search
    ends, is cut there: its AOS or LOS is the search's edge, and `cut_at_start` or `cut_at_end`
    says so.
    """

    aos: datetime
    los: datetime
    max_elevation_utc: datetime
    max_elevation_deg: float
    aos_azimuth_deg: float
    los_azimuth_deg: float
    cut_at_start: bool
    cut_at_end: bool


def find_passes(
    orbit: Orbit,
    stations: Sequence[PassStation],
    *,
    start: datetime,
    end: datetime,
    step: timedelta = SAMPLE_STEP,
) -> list[list[Pass]]:
    """Return each station's passes between two times, in time order, one list per station.

    The elevation is sampled every `step`, with the spacecraft's position computed once per
    sample and shared by all stations. AOS and LOS are then narrowed to 0.1 s by bisection, and
    the highest point by golden-section search. That search also finds a short pass that rises
    above the mask between two samples. Raises PropagationError if SGP4 fails.
    """
    sample_count = int((end - start) / step) + 1
    times = [start + step * index for index in range(sample_count)]
    if times[-1] < end:
        times.append(end)
    positions = [_earth_fixed(orbit, when) for when in times]
    return [
        _station_passes(
            orbit, station, times, [look_angles(station.position, p) for p in positions]
        )
        for station in stations
    ]


def _earth_fixed(orbit: Orbit, utc: datetime) -> Vector:
    return teme_to_earth_fixed(orbit.state_at(utc).position_km, utc)


def _station_passes(
    orbit: Orbit, station: PassStation, times: list[datetime], samples: list[LookAngles]
) -> list[Pass]:
    mask = station.elevation_mask_deg

    def seen_at(utc: datetime) -> LookAngles:
        return look_angles(station.position, _earth_fixed(orbit, utc))

    def height(utc: datetime) -> float:
        return seen_at(utc).elevation_deg - mask

    above = [sample.elevation_deg > mask for sample in samples]
    # Stretches above the mask, as (first sample index above, last sample index above).
    stretches: list[tuple[int, int]] = []
    index = 0
    while index < len(samples):
        if above[index]:
            first = index
            while index + 1 < len(samples) and above[index + 1]:
                index += 1
            stretches.append((first, index))
        index += 1

    passes = [
        _pass_over_stretch(times, samples, first, last, seen_at, height)
        for first, last in stretches
    ]
    passes += _passes_between_samples(times, samples, above, seen_at, height)
    return sorted(passes, key=lambda found: found.aos)


def _pass_over_stretch(
    times: list[datetime],
    samples: list[LookAngles],
    first: int,
    last: int,
    seen_at: Callable[[datetime], LookAngles],
    height: Callable[[datetime], float],
) -> Pass:
    cut_at_start = first == 0
    cut_at_end = last == len(times) - 1
    aos = times[0] if cut_at_start else _crossing(times[first - 1], times[first], height)
    los = times[-1] if cut_at_end else _crossing(times[last], times[last + 1], height)
    highest = max(range(first, last + 1), key=lambda index: samples[index].elevation_deg)
    peak_time = _highest_point(
        max(aos, times[max(highest - 1, 0)]),
        min(los, times[min(highest + 1, len(times) - 1)]),
        height,
    )
    return Pass(
        aos=aos,
        los=los,
        max_elevation_utc=peak_time,
        max_elevation_deg=seen_at(peak_time).elevation_deg,
        aos_azimuth_deg=seen_at(aos).azimuth_deg,
        los_azimuth_deg=seen_at(los).azimuth_deg,
        cut_at_start=cut_at_start,
        cut_at_end=cut_at_end,
    )


def _passes_between_samples(
    times: list[datetime],
    samples: list[LookAngles],
    above: list[bool],
    seen_at: Callable[[datetime], LookAngles],
    height: Callable[[datetime], float],
) -> list[Pass]:
    """Find passes whose whole time above the mask falls between samples.

    Such a pass shows only as a local maximum of elevation among samples that are all below the
    mask, so each such maximum is searched for its true highest point.
    """
    found = []
    for index in range(1, len(samples) - 1):
        before, here, after = (samples[i].elevation_deg for i in (index - 1, index, index + 1))
        if above[index - 1] or above[index] or above[index + 1]:
            continue
        if not (here >= before and here >= after):
            continue
        peak_time = _highest_point(times[index - 1], times[index + 1], height)
        if height(peak_time) <= 0:
            continue
        aos = _crossing(times[index - 1], peak_time, height)
        los = _crossing(peak_time, times[index + 1], height)
        found.append(
            Pass(
                aos=aos,
                los=los,
                max_elevation_utc=peak_time,
                max_elevation_deg=seen_at(peak_time).elevation_deg,
                aos_azimuth_deg=seen_at(aos).azimuth_deg,
                los_azimuth_deg=seen_at(los).azimuth_deg,
                cut_at_start=False,
                cut_at_end=False,
            )
        )
    return found


def _crossing(low: datetime, high: datetime, height: Callable[[datetime], float]) -> datetime:
    """Return the time within 0.1 s where `height` changes sign between `low` and `high`."""
    rising = height(low) <= 0
    while (high - low).total_seconds() > _PRECISION_S:
        middle = low + (high - low) / 2
        if (height(middle) <= 0) == rising:
            low = middle
        else:
            high = middle
    return low + (high - low) / 2


def _highest_point(low: datetime, high: datetime, height: Callable[[datetime], float]) -> datetime:
    """Return the time of the maximum of `height` between `low` and `high`, within 0.1 s.

    Assumes one maximum in the interval, which holds for the minute or so around a pass's peak.
    """
    span = high - low
    left, right = high - span * _GOLDEN, low + span * _GOLDEN
    left_height, right_height = height(left), height(right)
    while (high - low).total_seconds() > _PRECISION_S:
        if left_height < right_height:
            low, left, left_height = left, right, right_height
            right = low + (high - low) * _GOLDEN
            right_height = height(right)
        else:
            high, right, right_height = right, left, left_height
            left = high - (high - low) * _GOLDEN
            left_height = height(left)
    return low + (high - low) / 2
