"""An ESA week's values through the real Yamcs: `./manage.py test-yamcs`.

Values set at their own past timestamps in thrax-replay-esa-test must be archived as they are, and
a replay processor over them must play them back, so an ESA week plays as a CatSat stretch does.
"""

import os
import time
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.replay.esa_values import ChannelValue, YamcsEsaValues
from thrax.replay.playhead import PROCESSOR, YamcsReplayProcessor

pytestmark = pytest.mark.yamcs

YAMCS_URL = os.environ.get("THRAX_YAMCS_URL", "http://localhost:8090/yamcs")
INSTANCE = "thrax-replay-esa-test"
START = datetime(2000, 3, 6, tzinfo=UTC)
VALUES = [
    ChannelValue(
        channel=channel, at=START + timedelta(seconds=30 * step), value=channel + step / 10
    )
    for step in range(40)
    for channel in (1, 2, 100)
]


@pytest.fixture(scope="module")
def filled():
    values = YamcsEsaValues(YAMCS_URL, INSTANCE)
    values.clear()
    values.push(VALUES, lambda _: None)
    return values


def archived(channel: int) -> list[dict]:
    deadline = time.monotonic() + 15
    while True:
        response = httpx2.get(
            f"{YAMCS_URL}/api/archive/{INSTANCE}/parameters/ESA/CHANNEL_{channel}",
            # The pp table, where every value lands; the parameter archive isn't filled for ESA.
            params={
                "start": "2000-03-05T00:00:00Z",
                "stop": "2000-03-07T00:00:00Z",
                "limit": 100,
                "source": "replay",
            },
            timeout=10,
        )
        response.raise_for_status()
        samples = response.json().get("parameter", [])
        if len(samples) == 40 or time.monotonic() > deadline:
            return samples
        time.sleep(0.5)


@pytest.mark.usefixtures("filled")
def test_values_set_at_past_times_are_kept_at_those_times():
    samples = archived(100)

    assert len(samples) == 40
    newest = samples[0]
    assert newest["generationTime"] == "2000-03-06T00:19:30Z"
    assert newest["engValue"]["doubleValue"] == pytest.approx(103.9)


@pytest.mark.usefixtures("filled")
def test_a_replay_processor_plays_the_values_back():
    processor = YamcsReplayProcessor(YAMCS_URL, INSTANCE)
    processor.create(START, START + timedelta(minutes=20))
    try:
        processor.set_speed(60)
        processor.seek(START + timedelta(minutes=5), playing=True)
        deadline = time.monotonic() + 10
        while (at := processor.playhead().at) is None or at < START + timedelta(minutes=6):
            assert time.monotonic() < deadline, f"the playhead stayed at {at}"
            time.sleep(0.2)
        response = httpx2.post(
            f"{YAMCS_URL}/api/processors/{INSTANCE}/{PROCESSOR}/parameters:batchGet",
            json={"id": [{"name": "/ESA/CHANNEL_2"}]},
            timeout=10,
        )
        response.raise_for_status()
        [value] = response.json()["value"]
        played_at = datetime.fromisoformat(value["generationTime"])
        step = round((played_at - START).total_seconds() / 30)
        assert played_at >= START + timedelta(minutes=5)
        assert value["engValue"]["doubleValue"] == pytest.approx(2 + step / 10)
    finally:
        processor.delete()


def test_the_instance_has_no_link_at_all():
    response = httpx2.get(f"{YAMCS_URL}/api/links/{INSTANCE}", timeout=10)
    response.raise_for_status()

    assert response.json().get("links", []) == []


def test_channels_that_share_their_times_all_land_when_given_channel_by_channel():
    # Given to Yamcs channel by channel, some of these were silently lost; push puts them in time
    # order first.
    start = datetime(2001, 1, 1, tzinfo=UTC)
    values = YamcsEsaValues(YAMCS_URL, INSTANCE)
    values.clear()
    values.push(
        [
            ChannelValue(channel=channel, at=start + timedelta(seconds=30 * step), value=step)
            for channel in (1, 2, 3)
            for step in range(5000)
        ],
        lambda _: None,
    )

    for channel in (1, 2, 3):
        assert kept_count(channel, start, start + timedelta(days=3)) == 5000, channel


def kept_count(channel: int, start: datetime, end: datetime) -> int:
    """How many of a channel's values the pp table holds between two times."""
    deadline = time.monotonic() + 15
    while True:
        count, token = 0, None
        while True:
            params = {
                "start": start.isoformat().replace("+00:00", "Z"),
                "stop": end.isoformat().replace("+00:00", "Z"),
                "limit": 1000,
                "order": "asc",
                "source": "replay",
            }
            if token:
                params["next"] = token
            response = httpx2.get(
                f"{YAMCS_URL}/api/archive/{INSTANCE}/parameters/ESA/CHANNEL_{channel}",
                params=params,
                timeout=30,
            )
            response.raise_for_status()
            body = response.json()
            count += len(body.get("parameter", []))
            token = body.get("continuationToken")
            if not token:
                break
        if count == 5000 or time.monotonic() > deadline:
            return count
        time.sleep(0.5)
