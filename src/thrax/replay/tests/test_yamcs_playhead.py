"""Playing CatSat's recorded Frames on a real Yamcs replay processor: `./manage.py test-yamcs`.

The processor is the one the replay service drives, made on thrax-replay-test over the recorded
Frames, which each test run sends again (the instance archives each Frame once).
"""

import time
from datetime import UTC, datetime

import httpx2
import pytest
from satnogsdecoders import decoder
from satnogsdecoders.decoder.catsat import Catsat

from thrax.replay.playhead import PROCESSOR, Playhead, YamcsReplayProcessor
from thrax.replay.tests.recorded_catsat import CATSAT_FRAMES
from thrax.replay.tests.test_yamcs_catsat import INSTANCE, YAMCS_URL, archived, onboard_time, send

pytestmark = pytest.mark.yamcs

START = datetime(2026, 10, 30, 23, 0, tzinfo=UTC)
STOP = datetime(2026, 11, 1, 8, 0, tzinfo=UTC)


@pytest.fixture
def processor():
    for recorded in CATSAT_FRAMES.values():
        send(recorded.frame, recorded.received_at)
    for recorded in CATSAT_FRAMES.values():
        archived(f"/CATSAT/beacon_{recorded.frame[5]}", onboard_time(recorded.frame))
    replay_processor = YamcsReplayProcessor(YAMCS_URL, INSTANCE)
    replay_processor.create(START, STOP)
    yield replay_processor
    replay_processor.delete()


def playhead_reaches(
    processor: YamcsReplayProcessor, moment: datetime, within_s: float
) -> Playhead:
    deadline = time.monotonic() + within_s
    while True:
        playhead = processor.playhead()
        if playhead.at is not None and playhead.at >= moment:
            return playhead
        assert time.monotonic() < deadline, f"the playhead stayed at {playhead.at}"
        time.sleep(0.2)


def latest_value(name: str) -> dict:
    response = httpx2.post(
        f"{YAMCS_URL}/api/processors/{INSTANCE}/{PROCESSOR}/parameters:batchGet",
        json={"id": [{"name": name}]},
        timeout=10,
    )
    response.raise_for_status()
    [value] = response.json()["value"]
    return value


def test_a_new_processor_waits_paused_at_its_start(processor):
    assert processor.playhead() == Playhead(state="paused", at=START, speed=1)


def test_played_from_a_moment_it_gives_the_values_of_the_frames_it_passes(processor):
    beacon = CATSAT_FRAMES[1]
    reference = decoder.get_fields(Catsat.from_bytes(beacon.frame))
    at = onboard_time(beacon.frame)

    processor.set_speed(10)
    processor.seek(at.replace(second=25), playing=True)
    playing = playhead_reaches(processor, at, within_s=10)

    # Past the last Frame it may already have crossed the silence to the end: the speed holds.
    assert playing.speed == 10
    value = latest_value("/CATSAT/P60_BATT_V")
    assert datetime.fromisoformat(value["generationTime"]) == at
    assert value["engValue"]["doubleValue"] == pytest.approx(reference["p60_batt_v"] * 0.001)


def test_paused_the_playhead_holds(processor):
    processor.seek(datetime(2026, 10, 30, 23, 18, tzinfo=UTC), playing=False)
    held = processor.playhead()
    time.sleep(1.5)

    assert held.state == "paused"
    assert processor.playhead().at == held.at


def test_a_silence_between_passes_is_crossed_far_faster_than_the_speed(processor):
    # Measured on 2026-11-02: Yamcs 5.13.7 crosses a stretch with no packets at about 20 minutes
    # a second, whatever the speed, and plays at the speed only where there are packets.
    processor.seek(datetime(2026, 10, 30, 23, 20, tzinfo=UTC), playing=True)

    playhead_reaches(processor, datetime(2026, 10, 30, 23, 40, tzinfo=UTC), within_s=6)
