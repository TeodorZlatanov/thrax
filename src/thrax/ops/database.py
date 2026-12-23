"""The ops service's PostgreSQL schema, upgraded by Alembic at start."""

from pathlib import Path

from thrax import postgres


def upgrade_schema(database_url: str) -> None:
    """Bring the schema up to Alembic's head; an up-to-date database is left as it is."""
    postgres.upgrade_schema(database_url, Path(__file__).parent / "migrations")
