"""Alembic's entry point for the ops schema: online migrations only, against PostgreSQL."""

import os

from alembic import context
from sqlalchemy import create_engine

from thrax.ops.database import sqlalchemy_url

configured = context.config.get_main_option("sqlalchemy.url")
url = configured or sqlalchemy_url(os.environ["THRAX_DATABASE_URL"])

with create_engine(url).connect() as connection:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()
