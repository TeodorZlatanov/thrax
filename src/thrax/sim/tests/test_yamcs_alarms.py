"""Yamcs's alarms from the XTCE limits, against the real Yamcs: `./manage.py test-yamcs`.

Frames go to the thrax-test instance, as in test_yamcs_decoding.py. They are timed in 2021, a year
the decoding tests never use, and each run picks its own second in it.
"""

import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.sim.ccsds import DUMP_CHANNEL, LIVE_CHANNEL
from thrax.sim.housekeeping import OnboardMode, SafeReason
from thrax.sim.tests.test_yamcs_decoding import (
    SAMPLE,
    YAMCS_INSTANCE,
    YAMCS_URL,
    frame_of,
    realtime_value,
    send,
)

pytestmark = pytest.mark.yamcs

ALARM_WAIT_S = 10


@pytest.fixture
def moment() -> datetime:
    """A whole second in 2021 that no earlier run used."""
    return datetime(2021, 1, 1, tzinfo=UTC) + timedelta(seconds=int(time.time()) % 31_000_000)


def qualified_name(alarm: dict) -> str:
    """An alarm's parameter as "/BALKAN2/BAT_SOC": the active list splits off the namespace."""
    identity = alarm["id"]
    namespace = identity.get("namespace")
    return f"{namespace}/{identity['name']}" if namespace else identity["name"]


def active_alarm(name: str, *, processor: str = "realtime") -> dict | None:
    """The processor's active alarm on BALKAN2/`name`, if there is one."""
    response = httpx2.get(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/{processor}/alarms", timeout=10
    )
    response.raise_for_status()
    for alarm in response.json().get("alarms", []):
        if qualified_name(alarm) == f"/BALKAN2/{name}":
            return alarm
    return None


def acknowledge(alarm: dict, comment: str | None = None, *, processor: str = "realtime") -> None:
    response = httpx2.post(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/{processor}/alarms"
        f"{qualified_name(alarm)}/{alarm['seqNum']}:acknowledge",
        json={"comment": comment} if comment else {},
        timeout=10,
    )
    response.raise_for_status()


def wait_for(check, *, wait_s: float = ALARM_WAIT_S):
    """Return `check()`'s first truthy result, or its last result once `wait_s` has passed."""
    deadline = time.monotonic() + wait_s
    while True:
        result = check()
        if result or time.monotonic() > deadline:
            return result
        time.sleep(0.5)


def back_in_limits(name: str, at: datetime, *, processor: str = "realtime") -> None:
    """Send an in-limits sample at `at` and acknowledge `name`'s alarm, so the next one is new."""
    channel = DUMP_CHANNEL if processor == "dump" else LIVE_CHANNEL
    send(frame_of(SAMPLE, at, channel=channel))
    if processor == "realtime":
        wait_for(lambda: realtime_value("BAT_SOC") == SAMPLE.state_of_charge_pct)
    else:
        # The dump processor has no latest value to wait on; give it the time it takes to decode.
        time.sleep(1)
    alarm = active_alarm(name, processor=processor)
    if alarm is not None:
        acknowledge(alarm, processor=processor)
    assert wait_for(lambda: active_alarm(name, processor=processor) is None), (
        f"{name}'s alarm didn't clear"
    )


@pytest.mark.parametrize(
    ("offset_s", "state_of_charge", "severity"),
    [(0, 30.0, "WARNING"), (10, 10.0, "CRITICAL")],
)
def test_a_state_of_charge_past_its_limit_raises_an_alarm_at_that_level(
    moment, offset_s, state_of_charge, severity
):
    at = moment + timedelta(seconds=offset_s)
    back_in_limits("BAT_SOC", at)

    send(frame_of(replace(SAMPLE, state_of_charge_pct=state_of_charge), at + timedelta(seconds=1)))

    alarm = wait_for(lambda: active_alarm("BAT_SOC"))
    assert alarm is not None
    assert alarm["severity"] == severity
    # Yamcs rounds the onboard time to the millisecond, so it reads 1 ms late.
    triggered = datetime.fromisoformat(alarm["triggerTime"])
    assert abs(triggered - (at + timedelta(seconds=1))) < timedelta(milliseconds=500)
    trigger = alarm["parameterDetail"]["triggerValue"]
    assert trigger["engValue"]["doubleValue"] == state_of_charge
    assert trigger["rangeCondition"] == "LOW"


def test_safe_mode_raises_a_critical_alarm(moment):
    at = moment + timedelta(seconds=20)
    back_in_limits("OBC_MODE", at)
    safe = replace(SAMPLE, mode=OnboardMode.SAFE, safe_reason=SafeReason.COMMANDED, safe_since=at)

    send(frame_of(safe, at + timedelta(seconds=1)))

    alarm = wait_for(lambda: active_alarm("OBC_MODE"))
    assert alarm is not None
    assert alarm["severity"] == "CRITICAL"
    assert alarm["parameterDetail"]["triggerValue"]["engValue"]["stringValue"] == "SAFE"


def test_a_dumped_sample_past_its_limit_raises_an_alarm_at_its_own_time(moment):
    recorded_at = moment - timedelta(hours=3)
    back_in_limits("BAT_SOC", recorded_at, processor="dump")
    low = replace(SAMPLE, state_of_charge_pct=30.0)

    send(frame_of(low, recorded_at + timedelta(minutes=1), channel=DUMP_CHANNEL))

    alarm = wait_for(lambda: active_alarm("BAT_SOC", processor="dump"))
    assert alarm is not None
    assert alarm["severity"] == "WARNING"
    triggered = datetime.fromisoformat(alarm["triggerTime"])
    assert abs(triggered - (recorded_at + timedelta(minutes=1))) < timedelta(milliseconds=500)
    received = datetime.fromisoformat(alarm["parameterDetail"]["triggerValue"]["acquisitionTime"])
    assert received - triggered > timedelta(days=365)


def archived_alarm(name: str, triggered_at: datetime) -> dict | None:
    """The archive's record of BALKAN2/`name`'s alarm raised at `triggered_at`."""
    response = httpx2.get(
        f"{YAMCS_URL}/api/archive/{YAMCS_INSTANCE}/alarms",
        params={
            "start": (triggered_at - timedelta(milliseconds=500)).isoformat(),
            "stop": (triggered_at + timedelta(milliseconds=500)).isoformat(),
        },
        timeout=10,
    )
    response.raise_for_status()
    for alarm in response.json().get("alarms", []):
        if alarm["id"]["name"] == f"/BALKAN2/{name}":
            return alarm
    return None


def test_an_acknowledgement_and_its_comment_reach_the_archive(moment):
    at = moment + timedelta(seconds=30)
    back_in_limits("BAT_SOC", at)
    raised_at = at + timedelta(seconds=1)
    send(frame_of(replace(SAMPLE, state_of_charge_pct=30.0), raised_at))
    alarm = wait_for(lambda: active_alarm("BAT_SOC"))
    assert alarm is not None

    acknowledge(alarm, "Seen; battery warming up")

    def acknowledged() -> dict | None:
        archived = archived_alarm("BAT_SOC", datetime.fromisoformat(alarm["triggerTime"]))
        return archived if archived and "acknowledgeInfo" in archived else None

    archived = wait_for(acknowledged)
    assert archived is not None
    assert archived["acknowledgeInfo"]["acknowledgeMessage"] == "Seen; battery warming up"
    assert archived["seqNum"] == alarm["seqNum"]
    still_out = active_alarm("BAT_SOC")
    assert still_out is not None
    assert still_out["acknowledged"] is True


def change(alarm: dict, action: str, body: dict) -> None:
    response = httpx2.post(
        f"{YAMCS_URL}/api/processors/{YAMCS_INSTANCE}/realtime/alarms"
        f"{qualified_name(alarm)}/{alarm['seqNum']}:{action}",
        json=body,
        timeout=10,
    )
    response.raise_for_status()


def test_a_shelve_runs_for_its_duration_until_unshelved(moment):
    at = moment + timedelta(seconds=40)
    back_in_limits("BAT_SOC", at)
    send(frame_of(replace(SAMPLE, state_of_charge_pct=30.0), at + timedelta(seconds=1)))
    alarm = wait_for(lambda: active_alarm("BAT_SOC"))
    assert alarm is not None

    change(alarm, "shelve", {"shelveDuration": 3_600_000})

    shelved = wait_for(lambda: (active_alarm("BAT_SOC") or {}).get("shelveInfo"))
    assert shelved
    lasts = datetime.fromisoformat(shelved["shelveExpiration"]) - datetime.fromisoformat(
        shelved["shelveTime"]
    )
    assert lasts == timedelta(hours=1)

    change(alarm, "unshelve", {})

    assert wait_for(lambda: "shelveInfo" not in (active_alarm("BAT_SOC") or {}))
