"""The ops service's PostgreSQL: its schema, upgraded by Alembic at start, and its connections."""

from pathlib import Path

from alembic import command
from alembic.config import Config


def sqlalchemy_url(database_url: str) -> str:
    """Return `database_url` for SQLAlchemy, which Alembic runs on, with the psycopg 3 driver."""
    scheme, _, rest = database_url.partition("://")
    if scheme not in ("postgresql", "postgres"):
        raise ValueError(f"not a PostgreSQL URL: {scheme}://…")
    return f"postgresql+psycopg://{rest}"


def upgrade_schema(database_url: str) -> None:
    """Bring the schema up to Alembic's head; an up-to-date database is left as it is."""
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.set_main_option("sqlalchemy.url", sqlalchemy_url(database_url))
    command.upgrade(config, "head")
