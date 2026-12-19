"""The instance template on the real Yamcs: it must load, or Yamcs won't start the next time."""

import os
import time
from datetime import UTC, datetime

import httpx2
import pytest

from thrax.fleet.registry import MOST_EVER, FleetSpacecraft
from thrax.ops.spacecraft_instances import YamcsInstances
from thrax.ops.yamcs_client import YamcsClient

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")

# Yamcs can't delete an instance, so every run uses this one, on the last slot's ports, and leaves
# it stopped. No real satellite has the number.
SPACECRAFT = FleetSpacecraft(
    norad_id=999_999_999,
    name="TEMPLATE-TEST-SIM",
    colour="sand",
    model="16U",
    slot=MOST_EVER - 1,
    added_at=datetime(2026, 12, 19, tzinfo=UTC),
)


def _state() -> str:
    answer = httpx2.get(f"{YAMCS_URL}/api/instances/{SPACECRAFT.yamcs_instance}", timeout=10)
    return answer.json()["state"]


def _until(state: str) -> None:
    deadline = time.monotonic() + 30
    while _state() != state:
        assert time.monotonic() < deadline, f"It is {_state()}, not {state}"
        time.sleep(0.5)


def test_a_spacecraft_s_instance_is_made_from_the_template_and_stopped() -> None:
    instances = YamcsInstances(YAMCS_URL)
    try:
        instances.keep_running(SPACECRAFT)
        _until("RUNNING")
        assert instances.keep_running(SPACECRAFT)

        limits = httpx2.get(
            f"{YAMCS_URL}/api/mdb/{SPACECRAFT.yamcs_instance}/parameters/BALKAN2/BUS_P", timeout=10
        ).json()["type"]["defaultAlarm"]["staticAlarmRanges"]
        links = httpx2.get(f"{YAMCS_URL}/api/links/{SPACECRAFT.yamcs_instance}", timeout=10).json()[
            "links"
        ]

        assert {each["level"]: each["maxInclusive"] for each in limits} == {
            "WARNING": 40,
            "CRITICAL": 50,
        }
        assert {link["status"] for link in links} == {"OK"}
        assert (
            YamcsClient(YAMCS_URL, instance=SPACECRAFT.yamcs_instance).commands_since(
                SPACECRAFT.added_at
            )
            == []
        )
    finally:
        instances.keep_stopped(SPACECRAFT)
    _until("OFFLINE")
