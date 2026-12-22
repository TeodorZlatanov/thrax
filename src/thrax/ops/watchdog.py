"""When each spacecraft's ground-contact watchdog runs out, as the ground can tell.

The Onboard Software enters safe mode after 48 hours without accepting a Command. Telemetry
doesn't say when it last did, so this counts from the Commands whose acceptance report came down.
Every doubt is settled towards less time: a lost report, or a history that is missing a Command,
makes it run out sooner here than onboard.
"""

from datetime import datetime, timedelta

from pydantic import BaseModel

from thrax.ops.yamcs_client import CommandRecord
from thrax.spacecraft_model.figures import MODEL_FILES, ModelName, load_spacecraft_model

WATCHDOGS: dict[ModelName, timedelta] = {
    model: timedelta(hours=load_spacecraft_model(model).safe_mode.watchdog_hours.value)
    for model in MODEL_FILES
}
"""How long each model goes without a valid Command before it enters safe mode."""

QUEUED_AT_MOST = timedelta(hours=24)
"""Yamcs lists a Command by when it was issued, so one that waited for a Pass before it went up
is looked for this much further back."""


class SpacecraftWatchdog(BaseModel):
    """A flying spacecraft's watchdog, as S8 and S17 count it down."""

    mission: str
    known: bool
    """False when its Yamcs can't be read, so there is nothing to count from."""
    runs_out_at: datetime | None
    """None when it isn't known, or when it has already run out."""


def watchdog_runs_out_at(
    records: list[CommandRecord], *, added_at: datetime, watchdog: timedelta, now: datetime
) -> datetime | None:
    """Return when the watchdog runs out, or None when it already has.

    It counts from the last Command in `records` the spacecraft accepted, at the time it was sent,
    or from `added_at`, when the spacecraft began to fly.
    """
    last_contact = max([added_at, *(record.sent_at for record in records if record.accepted)])
    runs_out_at = last_contact + watchdog
    return runs_out_at if runs_out_at > now else None
