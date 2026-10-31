"""A Telemetry check's verdict: PASS or FAIL on the first value received after its step opened.

A value received before the step opened never counts, so a reading from before a Command can't
pass a check meant to show what the Command did.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from thrax.ops.procedures import TelemetryCheck
from thrax.ops.yamcs_client import ReceivedValue


class CheckReading(BaseModel):
    """What a Telemetry check sees now: a fresh value and its verdict, or nothing yet."""

    value: str | None
    """The value as text, a label for an enumeration; None while no fresh value has come."""
    received_at: datetime | None
    outcome: Literal["PASS", "FAIL"] | None


def value_text(value: float | int | str) -> str:
    """A value as the run records it: 96.5, not 96.50000001; a whole number without ".0"."""
    if isinstance(value, float):
        return f"{value:.6g}" if not value.is_integer() else str(int(value))
    return str(value)


def passes(check: TelemetryCheck, value: float | int | str) -> bool:
    """Whether `value` passes `check`: one of its labels, or between its min and max."""
    if check.labels is not None:
        return isinstance(value, str) and value in check.labels
    if isinstance(value, str):
        return False
    return (check.min is None or value >= check.min) and (check.max is None or value <= check.max)


def read_check(
    check: TelemetryCheck, newest: ReceivedValue | None, opened_at: datetime
) -> CheckReading:
    """Judge `newest` against `check`, counting it only if it came after `opened_at`."""
    if newest is None or newest.received_at <= opened_at:
        return CheckReading(value=None, received_at=None, outcome=None)
    value = newest.value
    passed = passes(check, value)
    return CheckReading(
        value=value_text(value),
        received_at=newest.received_at,
        outcome="PASS" if passed else "FAIL",
    )
