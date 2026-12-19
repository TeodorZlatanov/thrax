"""Every element set ever fetched, one file per epoch, plus the record of the last fetch attempt."""

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

BALKAN_2_CATALOGUE_NUMBER = 69024
LAST_ATTEMPT_FILE_NAME = "last-fetch-attempt.json"
"""BALKAN-2's; another spacecraft's has its catalogue number in front."""

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StoredElementSet:
    """One OMM element set as fetched, with when and where it came from."""

    element_set: dict
    epoch: datetime
    fetched_at: datetime
    source_url: str


@dataclass(frozen=True)
class FetchAttempt:
    """One request to CelesTrak and how it went; the rate limit counts from it."""

    at: datetime
    outcome: Literal["success", "failure"]
    message: str


def epoch_of(element_set: dict) -> datetime:
    """Return an OMM element set's epoch; OMM epochs are UTC without a zone."""
    return datetime.fromisoformat(element_set["EPOCH"]).replace(tzinfo=UTC)


class ElementSetStore:
    """One spacecraft's files in `orbit-data`; element sets are only ever added to it."""

    def __init__(self, folder: Path, catalogue_number: int = BALKAN_2_CATALOGUE_NUMBER) -> None:
        """Keep `catalogue_number`'s files in `folder`, which must exist and be writable."""
        self._folder = folder
        self._catalogue_number = catalogue_number
        self._last_attempt_file = folder / (
            LAST_ATTEMPT_FILE_NAME
            if catalogue_number == BALKAN_2_CATALOGUE_NUMBER
            else f"{catalogue_number}-{LAST_ATTEMPT_FILE_NAME}"
        )

    def add(self, element_set: dict, *, fetched_at: datetime, source_url: str) -> bool:
        """Store an element set unless its epoch is already stored; return whether it was new."""
        epoch = epoch_of(element_set)
        path = self._path_for(epoch)
        if path.exists():
            return False
        record = {
            "element_set": element_set,
            "fetched_at": fetched_at.isoformat(),
            "source_url": source_url,
        }
        partial = path.with_suffix(".partial")
        partial.write_text(json.dumps(record, indent=2))
        partial.replace(path)
        return True

    def newest(self) -> StoredElementSet | None:
        """Return the stored element set with the latest epoch, or None when there are none."""
        # File names hold the epoch in a form that sorts in time order.
        paths = sorted(
            self._folder.glob(f"{self._catalogue_number}-[0-9][0-9][0-9][0-9]-*.json"), reverse=True
        )
        for path in paths:
            stored = self._read(path)
            if stored:
                return stored
        return None

    def last_attempt(self) -> FetchAttempt | None:
        """Return the last fetch attempt, or None before the first one."""
        path = self._last_attempt_file
        try:
            saved = json.loads(path.read_text())
            outcome = saved["outcome"]
            if outcome not in ("success", "failure"):
                raise ValueError(f"unknown outcome {outcome!r}")
            return FetchAttempt(
                at=datetime.fromisoformat(saved["at"]),
                outcome=outcome,
                message=str(saved["message"]),
            )
        except FileNotFoundError:
            return None
        except (ValueError, KeyError, TypeError) as error:
            # Treating it as missing allows one fetch now, which stays within the rate limit.
            logger.warning("Unreadable %s (%s); treating it as missing", path, error)
            return None

    def record_attempt(self, attempt: FetchAttempt) -> None:
        """Replace the record of the last fetch attempt."""
        path = self._last_attempt_file
        partial = path.with_suffix(".partial")
        partial.write_text(
            json.dumps(
                {
                    "at": attempt.at.isoformat(),
                    "outcome": attempt.outcome,
                    "message": attempt.message,
                }
            )
        )
        partial.replace(path)

    def _path_for(self, epoch: datetime) -> Path:
        stamp = epoch.strftime("%Y-%m-%dT%H-%M-%S.%fZ")
        return self._folder / f"{self._catalogue_number}-{stamp}.json"

    def _read(self, path: Path) -> StoredElementSet | None:
        try:
            record = json.loads(path.read_text())
            return StoredElementSet(
                element_set=record["element_set"],
                epoch=epoch_of(record["element_set"]),
                fetched_at=datetime.fromisoformat(record["fetched_at"]),
                source_url=record["source_url"],
            )
        except (ValueError, KeyError, TypeError) as error:
            logger.warning("Skipping unreadable element set file %s (%s)", path, error)
            return None
