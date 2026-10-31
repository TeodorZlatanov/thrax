"""Measured times: when each of a run's Faults was measured.

A Fault measured with nothing reached has no times, like one not measured yet: this tells them
apart, so it isn't measured again.

Revision ID: 0009
Revises: 0008
Create Date: 2026-10-31
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add when each Fault's times were measured."""
    op.add_column("scenario_fault", sa.Column("measured_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    """Drop it."""
    op.drop_column("scenario_fault", "measured_at")
