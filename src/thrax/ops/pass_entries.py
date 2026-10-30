"""The Logbook's pass entries: an AOS when a station comes into contact, a LOS with the totals."""

from datetime import datetime

from thrax.ops.logbook import AutomaticEntry, Logbook
from thrax.ops.stations_client import FinishedPass, StationsSource


def _aos_entry(station_id: str, station_name: str, aos_key: str, at: datetime) -> AutomaticEntry:
    return AutomaticEntry(
        at=at,
        kind="pass",
        text=f"AOS · {station_name.upper()}",
        subject_kind="station",
        subject_id=station_id,
        source_key=f"aos:{station_id}:{aos_key}",
    )


def _los_text(finished: FinishedPass) -> str:
    text = (
        f"LOS · {finished.station_name.upper()} · "
        f"{finished.frames_received:,} Frames, {finished.frames_lost:,} lost, "
        f"best {finished.best_link_margin_db:.1f} dB"
    )
    return f"{text} · cut" if finished.cut else text


class PassWatcher:
    """Writes the pass entries from the Ground Station Emulator; each is written once, ever.

    A Pass that began while the ops service was down still gets its AOS, from the pass log, since
    both come from the same AOS time and so share a source key.
    """

    def __init__(self, stations: StationsSource, logbook: Logbook) -> None:
        """Read `stations` and write to `logbook`."""
        self._stations = stations
        self._logbook = logbook

    def check_contact(self) -> None:
        """Write an AOS entry for each station in contact that hasn't one yet."""
        for link in self._stations.in_contact() or []:
            self._logbook.add_automatic(
                _aos_entry(link.station_id, link.station_name, link.aos.isoformat(), link.aos)
            )

    def check_passes(self) -> None:
        """Write a LOS entry, and the AOS if it is missing, for each Pass in the pass log."""
        for finished in self._stations.finished_passes() or []:
            self._logbook.add_automatic(
                _aos_entry(
                    finished.station_id,
                    finished.station_name,
                    finished.aos.isoformat(),
                    finished.aos,
                )
            )
            self._logbook.add_automatic(
                AutomaticEntry(
                    at=finished.los,
                    kind="pass",
                    text=_los_text(finished),
                    subject_kind="station",
                    subject_id=finished.station_id,
                    source_key=f"los:{finished.station_id}:{finished.aos.isoformat()}",
                )
            )
