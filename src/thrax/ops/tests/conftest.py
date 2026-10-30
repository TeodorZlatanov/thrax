"""The ops tests run against a real PostgreSQL: the `thrax_test` database, emptied for each test."""

import os

import psycopg
import pytest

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
