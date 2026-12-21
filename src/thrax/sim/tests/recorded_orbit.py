"""The committed BALKAN-2 element set, for tests that fly the real orbit."""

import json
from datetime import UTC, datetime
from pathlib import Path

from thrax.element_sets.store import ElementSetStore

ELEMENT_SET_FILE = Path(__file__).parents[2] / "astro/tests/data/balkan-2-2026-10-27T23-00-01.json"
RECORDED_ELEMENT_SET = json.loads(ELEMENT_SET_FILE.read_text())["omm"]
RECORDED_EPOCH = datetime(2026, 10, 27, 23, 0, 1, 327680, tzinfo=UTC)


def store_recorded_element_set(folder: Path, elements: dict = RECORDED_ELEMENT_SET) -> None:
    """Put the recorded element set, or `elements`, in `folder`, as Flight Dynamics would."""
    ElementSetStore(folder).add(
        elements, fetched_at=RECORDED_EPOCH, source_url="https://celestrak.org/"
    )
