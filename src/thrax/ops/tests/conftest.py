"""The ops tests run against a real PostgreSQL, in a test database emptied for each test."""

import os
import shutil
from urllib.parse import urlsplit

import psycopg
import pytest
from psycopg import sql

from thrax.ops.app import SCENARIOS_DIRECTORY
from thrax.ops.tests.scenario_files import COLD

TEST_DATABASE_URL = os.environ.get(
    "THRAX_TEST_DATABASE_URL", "postgresql://thrax:thrax@postgres:5432/thrax_test"
)


@pytest.fixture(scope="session")
def test_database_url(worker_id: str) -> str:
    """This process's test database: `thrax_test`, or `thrax_test_gw0` and so on under `-n`."""
    if worker_id == "master":
        return TEST_DATABASE_URL
    server = urlsplit(TEST_DATABASE_URL)
    name = f"{server.path.removeprefix('/')}_{worker_id}"
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
        database = sql.Identifier(name)
        connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(database))
        connection.execute(sql.SQL("CREATE DATABASE {}").format(database))
    return server._replace(path=f"/{name}").geturl()


@pytest.fixture
def database_url(test_database_url: str) -> str:
    """The test database with nothing in it: no tables, and no Alembic version."""
    with psycopg.connect(test_database_url, autocommit=True) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")
    return test_database_url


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
