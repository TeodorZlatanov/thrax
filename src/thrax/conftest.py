"""The services that keep a database are tested on a real PostgreSQL, emptied for each test."""

import os
from urllib.parse import urlsplit

import psycopg
import pytest
from psycopg import sql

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
