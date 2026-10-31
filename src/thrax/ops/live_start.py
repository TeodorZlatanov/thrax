"""A run's start taken from the Live Mission: its clock, its element set, its newest Telemetry.

The Live Simulator is never asked: the run starts from what mission control knows, the values
Yamcs last received, each with when it was received.
"""

from datetime import UTC, datetime

from pydantic import BaseModel

from thrax.ops.flight_dynamics_client import FlightDynamicsSource
from thrax.ops.scenarios import ScenarioStart
from thrax.ops.yamcs_client import YamcsSource

# Each start setting and the Telemetry parameter that reports it.
_PARAMETERS = {
    "state_of_charge_pct": "BAT_SOC",
    "mode": "OBC_MODE",
    "adcs_mode": "ADCS_MODE",
    "heater": "HEATER_MODE",
}


class LiveValue(BaseModel):
    """One value the run would start from, and when Yamcs received it."""

    parameter: str
    value: float | int | str | None
    received_at: datetime | None


class LiveStart(BaseModel):
    """What a run from the Live Mission's state would start from, or why it can't."""

    epoch: datetime
    element_set_epoch: datetime | None
    values: list[LiveValue]
    problem: str | None


def live_start(
    now: datetime, yamcs: YamcsSource, flight_dynamics: FlightDynamicsSource
) -> tuple[LiveStart, ScenarioStart | None]:
    """Read the Live Mission's start now; the second half is None when it can't be run."""
    in_use = flight_dynamics.element_set_in_use()
    received = {name: yamcs.received_value(parameter) for name, parameter in _PARAMETERS.items()}
    values = [
        LiveValue(
            parameter=_PARAMETERS[name],
            value=reading.value if reading else None,
            received_at=reading.received_at if reading else None,
        )
        for name, reading in received.items()
    ]
    missing = [value.parameter for value in values if value.received_at is None]
    problem = (
        "Flight Dynamics has no element set"
        if in_use is None
        else f"{missing[0]} has never been received"
        if missing
        else None
    )
    shown = LiveStart(
        epoch=now,
        element_set_epoch=datetime.fromisoformat(in_use.omm["EPOCH"]).replace(tzinfo=UTC)
        if in_use and "EPOCH" in in_use.omm
        else None,
        values=values,
        problem=problem,
    )
    readings = {name: reading for name, reading in received.items() if reading is not None}
    if problem is not None or in_use is None or len(readings) < len(_PARAMETERS):
        return shown, None
    start = ScenarioStart(
        epoch=now,
        element_set_file="",
        element_set=in_use.omm,
        element_set_fetched_at=in_use.fetched_at,
        element_set_source="The Live Mission's element set, from CelesTrak",
        state_of_charge_pct=float(readings["state_of_charge_pct"].value),
        mode=str(readings["mode"].value),
        adcs_mode=str(readings["adcs_mode"].value),
        heater=str(readings["heater"].value),
    )
    return shown, start
