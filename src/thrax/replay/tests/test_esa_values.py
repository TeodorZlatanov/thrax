"""Setting an ESA week's values in Yamcs, with Yamcs's API faked."""

import json
from datetime import UTC, datetime, timedelta

import httpx2
import pytest

from thrax.replay.esa_values import ChannelValue, YamcsEsaValues
from thrax.replay.opening import ReplayArchiveUnavailable

START = datetime(2000, 3, 6, tzinfo=UTC)


def week_of(count: int) -> list[ChannelValue]:
    return [
        ChannelValue(channel=index % 100 + 1, at=START + timedelta(seconds=18 * index), value=index)
        for index in range(count)
    ]


def test_values_are_set_at_their_own_times_400_to_a_request():
    asked: list[dict] = []

    def yamcs(request: httpx2.Request) -> httpx2.Response:
        assert (
            request.url.path
            == "/yamcs/api/processors/thrax-replay-esa/realtime/parameters:batchSet"
        )
        asked.append(json.loads(request.content))
        return httpx2.Response(200, json={})

    reported: list[int] = []
    YamcsEsaValues(
        "https://yamcs.test/yamcs", "thrax-replay-esa", transport=httpx2.MockTransport(yamcs)
    ).push(week_of(1000), reported.append)

    assert [len(each["request"]) for each in asked] == [400, 400, 200]
    assert reported == [400, 800, 1000]
    assert asked[0]["request"][1] == {
        "id": {"name": "/ESA/CHANNEL_2"},
        "value": {"type": "DOUBLE", "doubleValue": 1.0},
        "generationTime": "2000-03-06T00:00:18Z",
    }


def test_yamcs_refusing_values_says_why():
    refusing = httpx2.MockTransport(lambda _: httpx2.Response(413, text="Request Entity Too Large"))

    with pytest.raises(ReplayArchiveUnavailable, match="413"):
        YamcsEsaValues("https://yamcs.test/yamcs", "thrax-replay-esa", transport=refusing).push(
            week_of(3), lambda _: None
        )
