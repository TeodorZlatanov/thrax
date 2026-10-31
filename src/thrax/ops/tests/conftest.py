"""The ops tests run against a real PostgreSQL: the `thrax_test` database, emptied for each test."""

import os
import shutil

import psycopg
import pytest

from thrax.ops.app import SCENARIOS_DIRECTORY
from thrax.ops.tests.scenario_files import COLD

TEST_DATABASE_URL = os.environ.get(
    "THRAX_TEST_DATABASE_URL", "postgresql://thrax:thrax@postgres:5432/thrax_test"
)


@pytest.fixture
def database_url() -> str:
    """The test database with nothing in it: no tables, and no Alembic version."""
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
    return TEST_DATABASE_URL


@pytest.fixture
def cold_directory(tmp_path):
    """A Scenario folder with Cold: a heater that sticks, and one Fault of two."""
    (tmp_path / "element-sets").mkdir()
    shutil.copy(
        SCENARIOS_DIRECTORY / "element-sets" / "balkan-2-2026-10-29.json", tmp_path / "element-sets"
    )
    (tmp_path / "cold.yaml").write_text(COLD)
    return tmp_path
