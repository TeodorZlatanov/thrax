"""The replay service's ESA-ADB Mission 2: finding it, trusting it, and opening its weeks.

Each test writes a small Mission 2 in ESA-ADB's own format: one zipped pickle of a time-indexed
DataFrame per channel, labels.csv and anomaly_types.csv, beside a stand-in for Zenodo's zip.
"""

import hashlib
import json
import os
import pickle
import time
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from thrax.replay.app import create_app
from thrax.replay.celestrak import CatSatElementSets
from thrax.replay.esa_dataset import ALLOWED_GLOBALS, EsaDataset
from thrax.replay.esa_source import EsaSource
from thrax.replay.esa_values import YamcsEsaValues
from thrax.replay.playhead import YamcsReplayProcessor
from thrax.replay.tests.test_replay_api import FakeArchive, FakeYamcs

FIRST = datetime(2000, 3, 8, 12, tzinfo=UTC)
"""A Wednesday: the dataset's first sample, so its first week starts on Monday 6 March."""


def channel_file(path: Path, frame: object) -> None:
    """Write `frame` as ESA-ADB does: pickled, alone in a zip."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(path.stem, pickle.dumps(frame, protocol=4))


def mission_2(folder: Path, *, channels: int = 3, days: int = 7) -> str:
    """Write a small Mission 2 under `folder`; return its zip's MD5."""
    mission = folder / "ESA-Mission2"
    (mission / "channels").mkdir(parents=True)
    times = pd.date_range(FIRST, FIRST + timedelta(days=days), freq="5min")
    for channel in range(1, channels + 1):
        values = [channel * 100 + step for step in range(len(times))]
        channel_file(
            mission / "channels" / f"channel_{channel}.zip",
            pd.DataFrame({f"channel_{channel}": values}, index=times.tz_localize(None)),
        )
    (mission / "labels.csv").write_text(
        "ID,Channel,StartTime,EndTime\n"
        "id_1,channel_2,2000-03-09 00:00:00,2000-03-09 06:00:00\n"
        "id_2,channel_3,2000-03-12 20:00:00,2000-03-13 04:00:00\n"
        "id_3,channel_1,2000-03-14 00:00:00,2000-03-14 01:00:00\n",
        encoding="utf-8",
    )
    (mission / "anomaly_types.csv").write_text(
        "ID,Category\nid_1,Anomaly\nid_2,Rare Event\nid_3,Communication Gap\n", encoding="utf-8"
    )
    zipped = folder / "ESA-Mission2.zip"
    zipped.write_bytes(b"a stand-in for Zenodo's 4.1 GB")
    return hashlib.md5(zipped.read_bytes(), usedforsecurity=False).hexdigest()


class FakeEsaYamcs(FakeYamcs):
    """Yamcs for thrax-replay-esa: clearing and restarting the instance, and taking values."""

    def __init__(self) -> None:
        super().__init__()
        self.values: list[dict] = []
        self.cleared: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith(":executeSql"):
            self.cleared.append(json.loads(request.content)["statement"])
            return httpx2.Response(200, json={})
        if path.endswith(":purge") or path.endswith(":restart"):
            return httpx2.Response(200, json={})
        if path.startswith("/yamcs/api/instances/"):
            return httpx2.Response(200, json={"state": "RUNNING"})
        if path.endswith("parameters:batchSet"):
            self.values.extend(json.loads(request.content)["request"])
            return httpx2.Response(200, json={})
        return super().__call__(request)


def service(tmp_path: Path, checksum: str | None = None, yamcs: FakeEsaYamcs | None = None):
    data = tmp_path / "esa-adb"
    data.mkdir(exist_ok=True)
    kept = tmp_path / "replay-data"
    kept.mkdir(exist_ok=True)
    transport = httpx2.MockTransport(yamcs or FakeEsaYamcs())
    esa = EsaSource(
        EsaDataset(data, kept_in=kept, checksum=checksum or "not-checked"),
        YamcsEsaValues("https://yamcs.test/yamcs", "thrax-replay-esa", transport=transport),
        YamcsReplayProcessor("https://yamcs.test/yamcs", "thrax-replay-esa", transport=transport),
    )
    app = create_app(
        store_folder=kept,
        telemetry=None,
        element_sets=CatSatElementSets("https://celestrak.test/gp.php"),
        archive=FakeArchive(),
        processor=YamcsReplayProcessor(
            "https://yamcs.test/yamcs",
            "thrax-replay",
            transport=httpx2.MockTransport(FakeYamcs()),
        ),
        esa=esa,
        pause=lambda _: None,
    )
    return TestClient(app)


def checked(client: TestClient) -> dict:
    """The dataset's state once its check has finished."""
    deadline = time.monotonic() + 10
    while (state := client.get("/esa").json())["state"] == "checking":
        assert time.monotonic() < deadline, "the check never finished"
        time.sleep(0.02)
    return state


def opened(client: TestClient, week: str) -> dict:
    assert client.post(f"/esa/weeks/{week}/open").status_code == 202
    deadline = time.monotonic() + 10
    while (progress := client.get("/open").json())["state"] == "opening":
        assert time.monotonic() < deadline, "the week never opened"
        time.sleep(0.02)
    return progress


def test_the_dataset_isnt_called_missing_before_anyone_has_looked(tmp_path):
    dataset = EsaDataset(tmp_path, kept_in=tmp_path)

    before = dataset.state.state
    dataset.check()

    assert (before, dataset.state.state) == ("checking", "missing")


def test_without_mission_2_the_dataset_is_missing(tmp_path):
    assert checked(service(tmp_path)) == {"state": "missing", "reason": None, "weeks": []}


def test_a_zip_that_doesnt_match_zenodos_checksum_is_refused(tmp_path):
    mission_2(tmp_path / "esa-adb")

    state = checked(service(tmp_path, checksum="0b7505b7f0731ca037ee889ca2a520ce"))

    assert state["state"] == "refused"
    assert "checksum" in state["reason"]


class Planted:
    """A pickle that would call a function when loaded, as a swapped file might."""

    def __reduce__(self):
        return (os.getcwd, ())


def test_a_channel_file_asking_for_anything_but_pandas_and_numpy_is_refused(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb")
    channel_file(tmp_path / "esa-adb" / "ESA-Mission2" / "channels" / "channel_2.zip", Planted())

    state = checked(service(tmp_path, checksum=md5))

    assert state["state"] == "refused"
    assert "getcwd, which isn't allowed" in state["reason"]


def test_mission_2_is_offered_week_by_week_from_monday_to_monday(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb")

    state = checked(service(tmp_path, checksum=md5))

    # 8 March 12:00 to 15 March 12:00 touches the weeks of 6 and 13 March.
    assert state == {"state": "ready", "reason": None, "weeks": ["2000-03-06", "2000-03-13"]}


def test_a_check_that_passed_isnt_repeated_for_the_same_zip(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb")
    checked(service(tmp_path, checksum=md5))
    (tmp_path / "esa-adb" / "ESA-Mission2" / "channels" / "channel_1.zip").write_bytes(b"broken")

    # A broken channel would be refused if the check ran again; the kept result stands.
    assert checked(service(tmp_path, checksum=md5))["state"] == "ready"


def test_opening_a_week_sets_each_sample_in_yamcs_at_its_own_time(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb", channels=2)
    yamcs = FakeEsaYamcs()
    client = service(tmp_path, checksum=md5, yamcs=yamcs)
    checked(client)

    progress = opened(client, "2000-03-06")

    # Samples every 5 minutes from Wednesday 12:00 to before Monday: 1,296 a channel.
    assert progress["state"] == "open"
    assert (progress["kind"], progress["replay_id"], progress["step"]) == (
        "esa",
        "2000-03-06",
        "sending",
    )
    assert progress["sent"] == progress["total"] == 2 * 1296
    assert yamcs.cleared == ["delete from pp", "delete from events"]
    assert yamcs.values[0] == {
        "id": {"name": "/ESA/CHANNEL_1"},
        "value": {"type": "DOUBLE", "doubleValue": 100.0},
        "generationTime": "2000-03-08T12:00:00Z",
    }
    assert yamcs.processor is not None
    assert (
        yamcs.processor["replayRequest"]["start"],
        yamcs.processor["replayRequest"]["stop"],
    ) == (
        "2000-03-06T00:00:00Z",
        "2000-03-13T00:00:00Z",
    )
    assert client.get("/playhead").json()["state"] == "paused"


def test_an_opened_week_has_a_timeline_of_where_it_has_data(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb", channels=1)
    client = service(tmp_path, checksum=md5)
    checked(client)
    assert client.get("/esa/weeks/2000-03-06/timeline").status_code == 404

    opened(client, "2000-03-06")
    timeline = client.get("/esa/weeks/2000-03-06/timeline").json()

    assert [(each["start"], each["end"], each["frames"]) for each in timeline["heard"]] == [
        ("2000-03-08T12:00:00Z", "2000-03-12T23:55:00Z", 1296)
    ]


def test_only_the_datasets_weeks_open(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb", channels=1)
    client = service(tmp_path, checksum=md5)
    checked(client)

    assert client.post("/esa/weeks/1999-01-04/open").status_code == 404
    assert client.post("/esa/weeks/2000-03-07/open").status_code == 404


@pytest.mark.parametrize("week", ["2000-03-06", "2000-03-13"])
def test_no_week_opens_from_a_refused_dataset(tmp_path, week):
    mission_2(tmp_path / "esa-adb")
    client = service(tmp_path, checksum="never-matches")
    checked(client)

    assert client.post(f"/esa/weeks/{week}/open").status_code == 404


def test_a_channel_with_a_utc_index_is_read_as_it_is(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb", channels=1)
    times = pd.date_range("2000-03-08 12:00", periods=3, freq="1h", tz="UTC")
    channel_file(
        tmp_path / "esa-adb" / "ESA-Mission2" / "channels" / "channel_1.zip",
        pd.DataFrame({"channel_1": [1.0, 2.0, 3.0]}, index=times),
    )
    yamcs = FakeEsaYamcs()
    client = service(tmp_path, checksum=md5, yamcs=yamcs)
    checked(client)

    opened(client, "2000-03-06")

    assert [each["generationTime"] for each in yamcs.values] == [
        "2000-03-08T12:00:00Z",
        "2000-03-08T13:00:00Z",
        "2000-03-08T14:00:00Z",
    ]


def test_the_planted_pickle_never_ran(tmp_path, monkeypatch):
    md5 = mission_2(tmp_path / "esa-adb")
    channel_file(tmp_path / "esa-adb" / "ESA-Mission2" / "channels" / "channel_2.zip", Planted())
    calls: list[str] = []
    monkeypatch.setattr(os, "getcwd", lambda: calls.append("ran") or "/")

    checked(service(tmp_path, checksum=md5))

    assert calls == []


def test_labels_are_cut_at_the_weeks_edges(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb")
    dataset = EsaDataset(tmp_path / "esa-adb", kept_in=tmp_path, checksum=md5)
    dataset.check()

    labels = dataset.labels(datetime(2000, 3, 13).date())

    assert [(each.id, each.category, each.channel, each.start, each.end) for each in labels] == [
        (
            "id_2",
            "Rare Event",
            3,
            datetime(2000, 3, 13, tzinfo=UTC),
            datetime(2000, 3, 13, 4, tzinfo=UTC),
        ),
        (
            "id_3",
            "Communication Gap",
            1,
            datetime(2000, 3, 14, tzinfo=UTC),
            datetime(2000, 3, 14, 1, tzinfo=UTC),
        ),
    ]


def test_a_weeks_labels_are_served_under_truth_for_ops_alone(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb")
    client = service(tmp_path, checksum=md5)
    checked(client)

    labels = client.get("/truth/esa-weeks/2000-03-06/labels").json()

    assert [(each["id"], each["category"], each["end"]) for each in labels] == [
        ("id_1", "Anomaly", "2000-03-09T06:00:00Z"),
        ("id_2", "Rare Event", "2000-03-13T00:00:00Z"),
    ]
    assert client.get("/truth/esa-weeks/1999-01-04/labels").status_code == 404


def test_caddy_never_routes_truth_to_the_browser():
    caddyfile = (Path(__file__).parents[4] / "Caddyfile").read_text(encoding="utf-8")
    replay_block = caddyfile[caddyfile.index("handle_path /api/replay/*") :]
    replay_block = replay_block[: replay_block.index("}")]

    # Caddy runs respond before reverse_proxy, whatever their order in the block.
    assert "@truth path /truth /truth/*" in replay_block
    assert "respond @truth 404" in replay_block


def test_an_open_week_stays_open_when_the_service_restarts(tmp_path):
    md5 = mission_2(tmp_path / "esa-adb", channels=1)
    yamcs = FakeEsaYamcs()
    client = service(tmp_path, checksum=md5, yamcs=yamcs)
    checked(client)
    opened(client, "2000-03-06")

    restarted = service(tmp_path, checksum=md5, yamcs=yamcs)
    checked(restarted)

    assert restarted.get("/open").json()["replay_id"] == "2000-03-06"
    assert restarted.get("/playhead").json()["state"] == "paused"
    assert restarted.get("/esa/weeks/2000-03-06/timeline").status_code == 200


MISSION_2_GLOBALS = {
    ("builtins", "slice"),
    ("numpy", "dtype"),
    ("numpy", "ndarray"),
    ("numpy.core.multiarray", "_reconstruct"),
    ("numpy.core.numeric", "_frombuffer"),
    ("pandas._libs.arrays", "__pyx_unpickle_NDArrayBacked"),
    ("pandas._libs.internals", "_unpickle_block"),
    ("pandas.core.arrays.datetimes", "DatetimeArray"),
    ("pandas.core.frame", "DataFrame"),
    ("pandas.core.indexes.base", "Index"),
    ("pandas.core.indexes.base", "_new_Index"),
    ("pandas.core.indexes.datetimes", "DatetimeIndex"),
    ("pandas.core.indexes.datetimes", "_new_DatetimeIndex"),
    ("pandas.core.internals.managers", "BlockManager"),
}
"""Every global Mission 2's 100 channel files ask for, read from their opcodes on 2026-11-02."""


def test_the_safe_loader_allows_every_name_mission_2_asks_for():
    assert MISSION_2_GLOBALS <= ALLOWED_GLOBALS
