"""The ops tests' Scenario files, and the order of the tests that read Yamcs's archive."""

import shutil

import pytest

from thrax.ops.app import SCENARIOS_DIRECTORY
from thrax.ops.tests.scenario_files import COLD


@pytest.fixture
def cold_directory(tmp_path):
    """A Scenario folder with Cold: a heater that sticks, and one Fault of two."""
    (tmp_path / "element-sets").mkdir()
    shutil.copy(
        SCENARIOS_DIRECTORY / "element-sets" / "balkan-2-2026-10-29.json", tmp_path / "element-sets"
    )
    (tmp_path / "cold.yaml").write_text(COLD)
    return tmp_path


# These read what the Simulator's Yamcs tests send, so on an empty archive they must run after them.
ARCHIVE_READERS = {"test_yamcs_alarm_archive.py", "test_yamcs_value_ranges.py"}


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Run the tests that read Yamcs's archive last, after the tests that fill it."""
    items.sort(key=lambda item: item.path.name in ARCHIVE_READERS)
