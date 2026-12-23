"""The HTTP endpoints of what the Operator does about an alarm: acknowledging and shelving it.

The alarms themselves live in Yamcs, which the browser reads and only this changes (ADR 0007).
"""

from datetime import timedelta
from typing import Annotated, Any

from fastapi import FastAPI
from pydantic import Field

from thrax.made_by import MadeBy, Who
from thrax.ops.alarm_entries import LOOK_BACK, shelved_entry
from thrax.ops.logbook import LIVE
from thrax.ops.missions import Mission, Missions
from thrax.ops.yamcs_client import ActiveAlarm, AlarmAction, AlarmSettings
from thrax.ops.yamcs_refusals import yamcs_refusals

SHELVED_AT_MOST = timedelta(days=7)

RESPONSES: dict[int | str, dict[str, Any]] = {
    409: {"description": "Yamcs refused it, with its reason"},
    503: {"description": "Yamcs isn't responding"},
}


class AcknowledgedAlarm(ActiveAlarm):
    """An alarm to acknowledge, with the Operator's comment if they gave one."""

    comment: Annotated[str, Field(max_length=2000)] = ""


class ShelvedAlarm(ActiveAlarm):
    """An alarm to shelve, and for how long."""

    duration_ms: Annotated[int, Field(gt=0, le=SHELVED_AT_MOST.total_seconds() * 1000)]


def add_alarm_routes(app: FastAPI, *, missions: Missions) -> None:
    """Add the endpoints that change the active alarms of `missions`."""

    def change(
        mission: str,
        alarm: ActiveAlarm,
        action: AlarmAction,
        settings: AlarmSettings,
        by: MadeBy | None,
        shelved_for: timedelta | None = None,
    ) -> None:
        records = missions.of(mission, writing=True)
        at = records.now()
        with (
            yamcs_refusals(),
            records.yamcs_changes.of_alarm(alarm, action, at=at, by=by) as change_id,
        ):
            records.yamcs.change_alarm(alarm, action, settings)
        if action == "acknowledge":
            return
        archived = records.yamcs.alarms_since(at - LOOK_BACK) or []
        record = next(
            (
                each
                for each in reversed(archived)
                if (each.name, each.seq_num) == (alarm.name, alarm.seq_num)
            ),
            None,
        )
        records.logbook.add_automatic(
            shelved_entry(alarm, record, shelved_for, change=change_id, at=at, by=by)
        )

    @app.post("/alarms/acknowledge", status_code=204, responses=RESPONSES)
    def acknowledge(alarm: AcknowledgedAlarm, by: Who, mission: Mission = LIVE) -> None:
        """Acknowledge an active alarm; the Logbook records it from Yamcs's archive."""
        comment = alarm.comment.strip()
        change(mission, alarm, "acknowledge", {"comment": comment} if comment else {}, by)

    @app.post("/alarms/shelve", status_code=204, responses=RESPONSES)
    def shelve(alarm: ShelvedAlarm, by: Who, mission: Mission = LIVE) -> None:
        """Shelve an active alarm, which raises no notice until the time is over."""
        change(
            mission,
            alarm,
            "shelve",
            {"shelveDuration": alarm.duration_ms},
            by,
            timedelta(milliseconds=alarm.duration_ms),
        )

    @app.post("/alarms/unshelve", status_code=204, responses=RESPONSES)
    def unshelve(alarm: ActiveAlarm, by: Who, mission: Mission = LIVE) -> None:
        """Take a shelve back before it ends."""
        change(mission, alarm, "unshelve", {}, by)
