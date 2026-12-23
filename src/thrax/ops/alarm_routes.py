"""The HTTP endpoints of what the Operator does about an alarm: acknowledging and shelving it.

The alarms themselves live in Yamcs, which the browser reads and only this changes (ADR 0007).
"""

from datetime import timedelta
from typing import Annotated, Any

from fastapi import FastAPI
from pydantic import Field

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
        mission: str, alarm: ActiveAlarm, action: AlarmAction, settings: AlarmSettings
    ) -> None:
        yamcs = missions.of(mission, writing=True).yamcs
        with yamcs_refusals():
            yamcs.change_alarm(alarm, action, settings)

    @app.post("/alarms/acknowledge", status_code=204, responses=RESPONSES)
    def acknowledge(alarm: AcknowledgedAlarm, mission: Mission = LIVE) -> None:
        """Acknowledge an active alarm; the Logbook records it from Yamcs's archive."""
        comment = alarm.comment.strip()
        change(mission, alarm, "acknowledge", {"comment": comment} if comment else {})

    @app.post("/alarms/shelve", status_code=204, responses=RESPONSES)
    def shelve(alarm: ShelvedAlarm, mission: Mission = LIVE) -> None:
        """Shelve an active alarm, which raises no notice until the time is over."""
        change(mission, alarm, "shelve", {"shelveDuration": alarm.duration_ms})

    @app.post("/alarms/unshelve", status_code=204, responses=RESPONSES)
    def unshelve(alarm: ActiveAlarm, mission: Mission = LIVE) -> None:
        """Take a shelve back before it ends."""
        change(mission, alarm, "unshelve", {})
