"""PostgreSQL for the services that keep a database: its address, its creation, and its schema."""

from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql


def sqlalchemy_url(database_url: str) -> str:
    """Return `database_url` for SQLAlchemy, which Alembic runs on, with the psycopg 3 driver."""
    scheme, _, rest = database_url.partition("://")
    if scheme not in ("postgresql", "postgres"):
        raise ValueError(f"not a PostgreSQL URL: {scheme}://…")
    return f"postgresql+psycopg://{rest}"


def upgrade_schema(database_url: str, migrations: Path) -> None:
    """Bring the schema up to the head of `migrations`; an up-to-date one is left as it is."""
    config = Config()
    config.set_main_option("script_location", str(migrations))
    config.set_main_option("sqlalchemy.url", sqlalchemy_url(database_url))
    command.upgrade(config, "head")


def create_missing_database(database_url: str) -> None:
    """Create the database `database_url` names, if its server doesn't have it yet."""
    server = urlsplit(database_url)
    name = server.path.removeprefix("/")
    with psycopg.connect(server._replace(path="/postgres").geturl(), autocommit=True) as connection:
        found = connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
        if found.fetchone() is None:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
