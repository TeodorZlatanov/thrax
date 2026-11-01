"""Image rate error: how fast the body turned against its ADCS mode when an Image was taken.

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Keep each Image's rate error; capture reports from before it carry none."""
    op.add_column("image", sa.Column("rate_error_deg_s", sa.Float))


def downgrade() -> None:
    """Forget the rate error."""
    op.drop_column("image", "rate_error_deg_s")
