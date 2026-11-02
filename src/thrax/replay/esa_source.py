"""ESA-ADB Mission 2's weeks as a kind of Replay: read from the dataset, set in thrax-replay-esa."""

from datetime import UTC, date, datetime, time, timedelta

from thrax.replay.esa_dataset import DatasetRefused, EsaDataset
from thrax.replay.esa_values import YamcsEsaValues
from thrax.replay.opening import ReplayArchiveUnavailable, ReplayKind, Report
from thrax.replay.playhead import ReplayProcessor


class EsaSource:
    """A Mission 2 week, by its Monday in ISO form, opened into the thrax-replay-esa instance."""

    kind: ReplayKind = "esa"

    def __init__(
        self, dataset: EsaDataset, values: YamcsEsaValues, processor: ReplayProcessor
    ) -> None:
        """Read weeks from `dataset` and set them in Yamcs through `values`."""
        self.dataset = dataset
        self._values = values
        self.processor = processor

    def span(self, replay_id: str) -> tuple[datetime, datetime] | None:
        """Return the week's Monday 00:00 UTC and the next Monday's."""
        week = _week(replay_id)
        if week is None or not self.dataset.has_week(week):
            return None
        start = datetime.combine(week, time(), tzinfo=UTC)
        return start, start + timedelta(days=7)

    def fill(self, replay_id: str, report: Report) -> None:
        """Read the week's channels, clear thrax-replay-esa, then set every value at its time."""
        week = _week(replay_id)
        assert week is not None, "fill follows a span"
        try:
            values = self.dataset.week_values(
                week, lambda done, total: report("reading", done, total)
            )
        except DatasetRefused as error:
            raise ReplayArchiveUnavailable(f"Mission 2 can't be read: {error}") from error
        report("sending", 0, len(values))
        self._values.clear()
        self._values.push(values, lambda sent: report("sending", sent, len(values)))


def _week(replay_id: str) -> date | None:
    try:
        return date.fromisoformat(replay_id)
    except ValueError:
        return None
