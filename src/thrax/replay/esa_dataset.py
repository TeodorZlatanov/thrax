"""ESA-ADB Mission 2 (D34), as downloaded by hand into `data/esa-adb/`.

Zenodo's `ESA-Mission2.zip` sits in the folder beside what it unzips to, `ESA-Mission2/`: a
`channels/` folder of one zipped pickle per channel (a pandas DataFrame indexed by time),
`labels.csv` and `anomaly_types.csv`. The zip is checked against Zenodo's published MD5 once, and
every pickle is read by an unpickler that allows only the pandas and numpy names a DataFrame
needs, since unpickling can otherwise run anything a file holds.
"""

import hashlib
import io
import json
import logging
import pickle
import re
import zipfile
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from threading import Lock
from typing import Literal

import pandas as pd
from pydantic import BaseModel

from thrax.replay.esa_values import ChannelValue
from thrax.replay.timeline import Heard, Timeline

logger = logging.getLogger(__name__)

ZIP_NAME = "ESA-Mission2.zip"
MISSION_FOLDER = "ESA-Mission2"
ZENODO_MD5 = "0b7505b7f0731ca037ee889ca2a520ce"
"""Zenodo record 12528696's MD5 for ESA-Mission2.zip."""
CHECK_FILE = "esa-adb-check.json"
CHANNEL_FILE = re.compile(r"^channel_(\d+)\.zip$")
DATA_GAP = timedelta(minutes=10)
"""A silence across every channel longer than this is a gap on the week's timeline."""

ALLOWED_GLOBALS = frozenset(
    {
        ("builtins", "slice"),
        ("__builtin__", "slice"),
        ("_codecs", "encode"),
        ("datetime", "timedelta"),
        ("datetime", "timezone"),
        ("numpy", "dtype"),
        ("numpy", "ndarray"),
        ("numpy._core.multiarray", "_reconstruct"),
        ("numpy._core.numeric", "_frombuffer"),
        ("numpy.core.multiarray", "_reconstruct"),
        ("numpy.core.numeric", "_frombuffer"),
        ("pandas", "DataFrame"),
        ("pandas", "DatetimeIndex"),
        ("pandas", "DatetimeTZDtype"),
        ("pandas", "Index"),
        ("pandas", "StringDtype"),
        ("pandas._libs.arrays", "__pyx_unpickle_NDArrayBacked"),
        ("pandas._libs.internals", "_unpickle_block"),
        ("pandas.arrays", "DatetimeArray"),
        ("pandas.arrays", "StringArray"),
        ("pandas.core.indexes.base", "_new_Index"),
        ("pandas.core.indexes.datetimes", "_new_DatetimeIndex"),
        ("pandas.core.internals.managers", "BlockManager"),
        # The longer paths older pandas pickled the same classes under, as Mission 2's files do.
        ("pandas.core.frame", "DataFrame"),
        ("pandas.core.indexes.base", "Index"),
        ("pandas.core.indexes.datetimes", "DatetimeIndex"),
        ("pandas.core.arrays.datetimes", "DatetimeArray"),
        *(
            ("pandas._libs.tslibs.offsets", offset)
            for offset in ("Nano", "Micro", "Milli", "Second", "Minute", "Hour", "Day")
        ),
    }
)
"""Every (module, name) a pickled DataFrame of time-indexed numbers needs, recorded from pandas
3.1's own pickles at protocols 2, 4 and 5 and from Mission 2's 100 files, and nothing else.
`getattr` is left out on purpose: with it a pickle could reach any function, `pandas.read_pickle`
among them. It only serves a named time zone, which ESA's UTC data doesn't use."""


class DatasetRefused(Exception):
    """Mission 2 is there but can't be trusted or read; the message says why."""


class _DataFrameUnpickler(pickle.Unpickler):
    def find_class(self, module: str, name: str) -> object:
        if (module, name) not in ALLOWED_GLOBALS:
            raise DatasetRefused(f"a channel file asks for {module}.{name}, which isn't allowed")
        return super().find_class(module, name)


def read_channel(path: Path) -> pd.Series:
    """Return a channel file's samples, by UTC time, as numbers; raises DatasetRefused."""
    try:
        with zipfile.ZipFile(path) as archive:
            [member] = archive.namelist()
            frame = _DataFrameUnpickler(io.BytesIO(archive.read(member))).load()
    except (OSError, ValueError, zipfile.BadZipFile, pickle.UnpicklingError) as error:
        raise DatasetRefused(f"{path.name} can't be read ({error})") from error
    if not isinstance(frame, pd.DataFrame | pd.Series) or not isinstance(
        frame.index, pd.DatetimeIndex
    ):
        raise DatasetRefused(f"{path.name} isn't a channel indexed by time")
    series = frame.iloc[:, 0] if isinstance(frame, pd.DataFrame) else frame
    index = series.index
    series.index = index.tz_convert(UTC) if index.tz is not None else index.tz_localize(UTC)
    return pd.to_numeric(series, errors="coerce").dropna().sort_index()


class Label(BaseModel):
    """One of ESA's labelled intervals: an Anomaly, a Rare Event or a Communication Gap."""

    id: str
    category: Literal["Anomaly", "Rare Event", "Communication Gap"]
    channel: int | None
    start: datetime
    end: datetime


class DatasetState(BaseModel):
    """Whether Mission 2 is there and trusted, and the weeks it spans."""

    state: Literal["missing", "checking", "refused", "ready"]
    reason: str | None = None
    weeks: list[date] = []
    """Each week's Monday, oldest first."""


class EsaDataset:
    """Mission 2 in `folder`, checked once; the check's result is kept in `kept_in`."""

    def __init__(self, folder: Path, kept_in: Path, *, checksum: str = ZENODO_MD5) -> None:
        """Read Mission 2 from `folder` once its zip's MD5 is `checksum`."""
        self._folder = folder
        self._checksum = checksum
        self._check_file = kept_in / CHECK_FILE
        self._kept_in = kept_in
        self._lock = Lock()
        # Nobody has looked yet, so it isn't known to be missing.
        self._state = DatasetState(state="checking")
        self._coverage: dict[date, Timeline] = {}

    @property
    def state(self) -> DatasetState:
        """Return whether the dataset is there, being checked, refused or ready."""
        with self._lock:
            return self._state

    def check(self) -> None:
        """Find Mission 2, check its zip's MD5 and read every channel's span; run on a thread.

        A check that passed for this zip, by size and modification time, isn't repeated.
        """
        zip_path = self._folder / ZIP_NAME
        if not zip_path.is_file() or not self._channels_folder().is_dir():
            self._set(DatasetState(state="missing"))
            return
        stat = zip_path.stat()
        fingerprint = {"size": stat.st_size, "modified": stat.st_mtime}
        kept = self._kept_check()
        if kept is not None and kept.get("zip") == fingerprint:
            self._set(
                DatasetState(
                    state="ready", weeks=[date.fromisoformat(each) for each in kept["weeks"]]
                )
            )
            return
        self._set(DatasetState(state="checking"))
        try:
            if _md5(zip_path) != self._checksum:
                raise DatasetRefused(f"{ZIP_NAME} doesn't match Zenodo's checksum")
            starts, ends = [], []
            for _, path in self._channel_files():
                samples = read_channel(path)
                if len(samples):
                    starts.append(samples.index[0])
                    ends.append(samples.index[-1])
            if not starts:
                raise DatasetRefused("Mission 2's channels hold no samples")
            weeks = _weeks(min(starts).to_pydatetime(), max(ends).to_pydatetime())
        except DatasetRefused as error:
            logger.warning("ESA-ADB Mission 2 refused: %s", error)
            self._set(DatasetState(state="refused", reason=str(error)))
            return
        self._check_file.write_text(
            json.dumps({"zip": fingerprint, "weeks": [each.isoformat() for each in weeks]}),
            encoding="utf-8",
        )
        self._set(DatasetState(state="ready", weeks=weeks))

    def has_week(self, week: date) -> bool:
        """Return whether `week` is one of the dataset's weeks, once it is ready."""
        state = self.state
        return state.state == "ready" and week in state.weeks

    def week_values(self, week: date, report: Callable[[int, int], None]) -> list[ChannelValue]:
        """Return every channel's samples in the week, reporting channels read of all.

        Keeps the week's coverage for its timeline. Raises DatasetRefused.
        """
        start = datetime.combine(week, time(), tzinfo=UTC)
        end = start + timedelta(days=7)
        files = self._channel_files()
        values: list[ChannelValue] = []
        for done, (channel, path) in enumerate(files, start=1):
            samples = read_channel(path)
            in_week = samples[(samples.index >= start) & (samples.index < end)]
            values.extend(
                ChannelValue(channel=channel, at=at.to_pydatetime(), value=float(value))
                for at, value in in_week.items()
            )
            report(done, len(files))
        coverage = _coverage(sorted(value.at for value in values))
        with self._lock:
            self._coverage[week] = coverage
        # Kept beside the stretches, so a restart of the service still draws the open week.
        self._coverage_file(week).write_text(coverage.model_dump_json(), encoding="utf-8")
        return values

    def coverage(self, week: date) -> Timeline | None:
        """Return where the week has data, once it has been read; None before."""
        with self._lock:
            known = self._coverage.get(week)
        if known is not None:
            return known
        try:
            kept = Timeline.model_validate_json(
                self._coverage_file(week).read_text(encoding="utf-8")
            )
        except OSError, ValueError:
            return None
        with self._lock:
            self._coverage[week] = kept
        return kept

    def _coverage_file(self, week: date) -> Path:
        return self._kept_in / f"esa-week-{week.isoformat()}.json"

    def labels(self, week: date) -> list[Label]:
        """Return ESA's labels that touch the week, cut at its edges, one per ID and channel."""
        start = pd.Timestamp(datetime.combine(week, time(), tzinfo=UTC))
        end = start + pd.Timedelta(days=7)
        mission = self._folder / MISSION_FOLDER
        intervals = pd.read_csv(mission / "labels.csv", parse_dates=["StartTime", "EndTime"])
        categories = pd.read_csv(mission / "anomaly_types.csv").set_index("ID")["Category"]
        labels = []
        for row in intervals.to_dict("records"):
            first = _utc(row["StartTime"])
            last = _utc(row["EndTime"])
            if last < start or first >= end:
                continue
            match = CHANNEL_FILE.match(f"{row['Channel']}.zip")
            labels.append(
                Label(
                    id=str(row["ID"]),
                    category=categories[row["ID"]],
                    channel=int(match.group(1)) if match else None,
                    start=_plain(max(first, start)),
                    end=_plain(min(last, end)),
                )
            )
        return labels

    def _channels_folder(self) -> Path:
        return self._folder / MISSION_FOLDER / "channels"

    def _channel_files(self) -> list[tuple[int, Path]]:
        found = []
        for path in self._channels_folder().iterdir():
            match = CHANNEL_FILE.match(path.name)
            if match:
                found.append((int(match.group(1)), path))
        return sorted(found)

    def _kept_check(self) -> dict | None:
        try:
            return json.loads(self._check_file.read_text(encoding="utf-8"))
        except OSError, ValueError:
            return None

    def _set(self, state: DatasetState) -> None:
        with self._lock:
            self._state = state


def _md5(path: Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _weeks(first: datetime, last: datetime) -> list[date]:
    """Every Monday from the one on or before `first` to the last on or before `last`."""
    monday = first.date() - timedelta(days=first.weekday())
    weeks = []
    while monday <= last.date():
        weeks.append(monday)
        monday += timedelta(days=7)
    return weeks


def _coverage(times: list[datetime]) -> Timeline:
    """The stretches of the week with data, split wherever every channel falls silent."""
    heard: list[Heard] = []
    for each in _runs(times):
        heard.append(
            Heard(
                observation_id=None,
                observer="Mission 2",
                start=each[0],
                end=each[-1],
                frames=len(each),
            )
        )
    return Timeline(heard=heard, not_decoded=0, unreadable=0)


def _runs(times: list[datetime]) -> Iterator[list[datetime]]:
    run: list[datetime] = []
    for at in times:
        if run and at - run[-1] > DATA_GAP:
            yield run
            run = []
        run.append(at)
    if run:
        yield run


def _utc(value: str | datetime) -> pd.Timestamp:
    """A label's time as UTC; raises DatasetRefused for one that isn't a time."""
    moment = pd.Timestamp(value)
    if not isinstance(moment, pd.Timestamp):
        raise DatasetRefused(f"labels.csv has a time that isn't one: {value!r}")
    return moment.tz_convert(UTC) if moment.tzinfo is not None else moment.tz_localize(UTC)


def _plain(moment: object) -> datetime:
    assert isinstance(moment, pd.Timestamp), "a label's times are checked by _utc"
    plain = moment.to_pydatetime()
    assert isinstance(plain, datetime), "a label's times are checked by _utc"
    return plain
